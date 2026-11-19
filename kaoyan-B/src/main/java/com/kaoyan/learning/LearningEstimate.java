package com.kaoyan.learning;

import com.kaoyan.service.ChatRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;

/** Computes experimental score scenarios from the authenticated user's independent practice. */
@Service
@RequiredArgsConstructor
@ConditionalOnProperty(name = "kaoyan.estimate.enabled", havingValue = "true")
public class LearningEstimate {
    public record Range(double lower, double upper) {}
    public record Score(String version, String dataVersion, LocalDateTime asOf, LocalDateTime latestEvidenceAt,
                        double coverage, boolean lowCoverage, Range range, Double point) {}
    public record ChapterResult(String subject, String chapter, double weight, int independentSamples,
                                double weightedSamples, boolean covered, int availableQuestions,
                                int recommendedQuestions, boolean inventoryLimit) {}
    public record Result(Score score, List<ChapterResult> chapters, int requestedQuestions, int unallocatedQuestions) {}

    private static final double SECONDS_PER_DAY = 86_400.0;
    private final LearningProfileEngine profile = new LearningProfileEngine();
    private final EstimateRules rules;
    private final LearningEvidence evidence;
    private final ChatRepository db;

    private static final class ChapterState {
        final EstimateRules.Chapter chapter;
        int count;
        double right;
        double wrong;
        int available;
        int assigned;

        ChapterState(EstimateRules.Chapter chapter) {
            this.chapter = chapter;
        }

        double samples() { return right + wrong; }
        double mean() { return (1 + right) / (2 + samples()); }
        double deviation() { return Math.sqrt(mean() * (1 - mean()) / (3 + samples())); }
    }

    private record EvidenceSnapshot(List<ChapterState> chapters, LocalDateTime asOf, LocalDateTime latest) {}

    @Transactional(readOnly = true)
    public Result estimate(long owner, int requested) {
        var snapshot = collect(owner);
        var byKey = new LinkedHashMap<EstimateRules.Chapter, ChapterState>();
        for (var chapter : snapshot.chapters) byKey.put(chapter.chapter, chapter);
        for (var row : db.rows("""
                SELECT q.subject,q.knowledge_point FROM question q
                WHERE q.active=1 AND q.review_status='APPROVED' AND q.question_type='SINGLE_CHOICE'
                AND NOT EXISTS (SELECT 1 FROM question_version v
                    WHERE v.question_id=q.id AND v.version=q.version AND v.withdrawn=1)
                AND NOT EXISTS (SELECT 1 FROM practice_record r
                    WHERE r.user_id=? AND r.question_id=q.id AND r.answered_at IS NOT NULL)
                """, owner)) {
            var chapter = rules.chapterOf((String) row.get("subject"), (String) row.get("knowledgePoint"));
            if (chapter != null) byKey.get(chapter).available++;
        }
        int unallocated = allocate(snapshot.chapters, requested);
        var chapters = new ArrayList<ChapterResult>();
        for (var state : snapshot.chapters) {
            chapters.add(new ChapterResult(state.chapter.key().subject(), state.chapter.key().name(), state.chapter.weight(),
                    state.count, state.samples(), covered(state), state.available, state.assigned,
                    state.assigned == state.available));
        }
        return new Result(scoreOf(snapshot), List.copyOf(chapters), requested, unallocated);
    }

    @Transactional(readOnly = true)
    public Score score(long owner) {
        return scoreOf(collect(owner));
    }

    private EvidenceSnapshot collect(long owner) {
        var at = ManagedPracticeService.now();
        var chapters = new LinkedHashMap<EstimateRules.Chapter, ChapterState>();
        for (var chapter : rules.chapters) chapters.put(chapter, new ChapterState(chapter));
        var eligible = evidence.forProfile(owner).stream().filter(entry -> {
            var row = entry.record();
            return row.getAnsweredAt() != null && !row.getAnsweredAt().isAfter(at)
                    && row.getQuestionSnapshot() != null && "SINGLE_CHOICE".equals(row.getQuestionSnapshot().get("questionType"))
                    && (Integer.valueOf(1).equals(row.getIsCorrect()) || Integer.valueOf(0).equals(row.getIsCorrect()));
        }).toList();
        LocalDateTime latest = null;
        for (var row : profile.independent(eligible)) {
            var question = row.getQuestionSnapshot();
            var chapter = rules.chapterOf((String) question.get("subject"), (String) question.get("knowledgePoint"));
            if (chapter == null) continue;
            var state = chapters.get(chapter);
            double days = Duration.between(row.getAnsweredAt(), at).toMillis() / (1000 * SECONDS_PER_DAY);
            double weight = Math.pow(0.5, days / rules.parameters.practiceHalfLifeDays());
            if (row.getIsCorrect() == 1) state.right += weight;
            else state.wrong += weight;
            state.count++;
            if (latest == null || latest.isBefore(row.getAnsweredAt())) latest = row.getAnsweredAt();
        }
        return new EvidenceSnapshot(List.copyOf(chapters.values()), at, latest);
    }

    private Score scoreOf(EvidenceSnapshot snapshot) {
        double weight = 0;
        double lower = 0;
        double upper = 0;
        double midpoint = 0;
        int covered = 0;
        for (var state : snapshot.chapters) {
            double chapterWeight = state.chapter.weight();
            if (!covered(state)) {
                upper += chapterWeight;
                continue;
            }
            covered++;
            weight += chapterWeight;
            double mean = state.mean();
            double deviation = state.deviation();
            lower += chapterWeight * rules.scoreRate(Math.max(0, mean - deviation));
            upper += chapterWeight * rules.scoreRate(Math.min(1, mean + deviation));
            midpoint += chapterWeight * rules.scoreRate(mean);
        }
        boolean complete = covered == snapshot.chapters.size();
        double coverage = complete ? 1 : Math.min(1, weight / EstimateRules.MAX_SCORE);
        Range range = covered == 0 ? null : new Range(lower, Math.min(EstimateRules.MAX_SCORE, upper));
        return new Score(rules.parameters.version(), rules.dataVersion, snapshot.asOf, snapshot.latest, coverage,
                coverage < rules.parameters.lowCoverageThreshold(), range, complete ? midpoint : null);
    }

    private boolean covered(ChapterState state) {
        return state.samples() >= rules.parameters.minimumWeightedSamples();
    }

    private int allocate(List<ChapterState> chapters, int remaining) {
        for (var state : chapters) {
            int gap = (int) Math.ceil(rules.parameters.minimumWeightedSamples() - state.samples());
            state.assigned = Math.min(remaining, Math.min(state.available, Math.max(0, gap)));
            remaining -= state.assigned;
        }
        while (remaining > 0) {
            ChapterState best = null;
            double bestGain = -1;
            for (var state : chapters) {
                if (state.assigned == state.available) continue;
                double gain = state.chapter.weight() * (rateAfter(state, state.assigned + 1) - rateAfter(state, state.assigned));
                if (gain > bestGain) {
                    best = state;
                    bestGain = gain;
                }
            }
            if (best == null) break;
            best.assigned++;
            remaining--;
        }
        return remaining;
    }

    private double rateAfter(ChapterState state, int count) {
        double mean = state.mean();
        double ceiling = Math.max(mean, rules.parameters.practiceMasteryCeiling());
        double improvement = (ceiling - mean) * -Math.expm1(-count / rules.parameters.practiceTimeConstant());
        return rules.scoreRate(mean + improvement);
    }
}
