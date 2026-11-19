package com.kaoyan.learning;

import com.kaoyan.common.ApiException;
import com.kaoyan.dto.response.ScoreStatisticVO;
import com.kaoyan.learning.LearningEstimate.Range;
import com.kaoyan.service.SchoolScoreStatistics;
import com.kaoyan.service.SchoolScoreStatistics.ComparisonRow;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Digits;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Set;

/** Read-only comparison to user-provided historical initial-exam total scores. */
@Service
@RequiredArgsConstructor
@ConditionalOnProperty(name = "kaoyan.estimate.enabled", havingValue = "true")
public class SchoolScoreComparison {
    public enum ScoreSource { ESTIMATE, MOCK }
    public enum DegreeType { academic, professional }
    public enum Mode { DIFFERENCE, OTHER_SUBJECTS_REQUIRED, NO_408_SCORE, DATA_UNAVAILABLE }

    public record Request(
            @NotNull @Pattern(regexp = "[12][123]408") String examCombo,
            @Positive Long schoolId,
            @Pattern(regexp = "[0-9]{6}") String majorCode,
            @Size(max = 32) String province,
            DegreeType degreeType,
            @NotNull ScoreSource scoreSource,
            @DecimalMin("0") @DecimalMax("150") @Digits(integer = 3, fraction = 2) BigDecimal mock408,
            @DecimalMin("0") @DecimalMax("100") @Digits(integer = 3, fraction = 2) BigDecimal politics,
            @DecimalMin("0") @DecimalMax("100") @Digits(integer = 3, fraction = 2) BigDecimal english,
            @DecimalMin("0") @DecimalMax("150") @Digits(integer = 3, fraction = 2) BigDecimal math,
            @Positive @Max(1_000_000) Integer pageNum,
            @Positive @Max(50) Integer pageSize) {}

    public record Metric(Range range, boolean exceedsOtherSubjectsMaximum) {}
    public record Item(ScoreStatisticVO statistic, DegreeType degreeType, boolean conflict, boolean smallSample,
                       Metric retest, Metric minimum, Metric median) {}
    public record Group(long id, long schoolId, String schoolName, String province, boolean possibleSamePool,
                        List<Item> items) {}
    public record Result(Mode mode, ScoreSource scoreSource, Range score408, Range totalScore,
                         LearningEstimate.Score estimate, String notice,
                         List<Group> groups, int total, int pageNum, int pageSize) {}

    private record Program(long schoolId, String college, String majorCode, String majorName, String examCombo) {}
    // Same signature used by the importer to flag POSSIBLE_SAME_POOL.
    private record Pool(long schoolId, int year, String examCombo, Double minimum, Double median, int admitted) {}
    private record GroupKey(Long rowId, Pool pool) {}

    private static final String NOTICE = SchoolScoreStatistics.NOTICE + " 历史数值待核实。";
    private static final Set<String> CONFLICT_FLAGS = Set.of(
            "MIN_ABOVE_MEDIAN", "MAX_BELOW_MEDIAN", "AVG_OUT_OF_RANGE", "LINE_ABOVE_MIN");
    private static final int OTHER_SUBJECTS_MAXIMUM = 350;

    private final SchoolScoreStatistics statistics;
    private final LearningEstimate learning;

    @Transactional(readOnly = true)
    public Result compare(long owner, Request request) {
        if (request.scoreSource == ScoreSource.MOCK && request.mock408 == null) {
            throw new ApiException(400, "请填写本次408整卷模考分");
        }
        int page = request.pageNum == null ? 1 : request.pageNum;
        int size = request.pageSize == null ? 20 : request.pageSize;
        String province = request.province == null || request.province.isBlank() ? null : request.province.strip();
        var rows = statistics.forComparison(request.examCombo, request.schoolId, request.majorCode, province);
        if (rows == null) {
            return new Result(Mode.DATA_UNAVAILABLE, request.scoreSource, null, null, null, NOTICE, List.of(), 0, page, size);
        }
        var estimate = request.scoreSource == ScoreSource.ESTIMATE ? learning.score(owner) : null;
        Range score408 = estimate == null ? point(request.mock408.doubleValue())
                : estimate.point() == null ? estimate.range() : point(estimate.point());
        boolean complete = request.politics != null && request.english != null && request.math != null;
        Range total = score408 != null && complete
                ? shift(score408, request.politics.add(request.english).add(request.math).doubleValue()) : null;
        Mode mode = score408 == null ? Mode.NO_408_SCORE : total == null ? Mode.OTHER_SUBJECTS_REQUIRED : Mode.DIFFERENCE;

        var groupRows = groups(rows, request.degreeType);
        int from = Math.min(groupRows.size(), (page - 1) * size);
        int to = Math.min(groupRows.size(), from + size);
        var groups = new ArrayList<Group>(to - from);
        for (var members : groupRows.subList(from, to)) {
            var first = members.get(0);
            var items = members.stream().map(row -> item(row.score(), score408, total)).toList();
            groups.add(new Group(first.score().id(), first.schoolId(), first.schoolName(), first.province(),
                    first.score().flags().contains("POSSIBLE_SAME_POOL"), items));
        }
        return new Result(mode, request.scoreSource, score408, total, estimate, NOTICE, List.copyOf(groups),
                groupRows.size(), page, size);
    }

    private static List<List<ComparisonRow>> groups(List<ComparisonRow> rows, DegreeType degreeFilter) {
        // The DAO orders newer years first within a school. Keep every observation in the latest year.
        var latestYear = new LinkedHashMap<Program, Integer>();
        var groups = new LinkedHashMap<GroupKey, List<ComparisonRow>>();
        for (var row : rows) {
            var s = row.score();
            if (degreeFilter != null && degreeFilter != degreeOf(s.majorCode())) continue;
            var program = new Program(row.schoolId(), s.college(), s.majorCode(), s.majorName(), s.examCombo());
            if (!s.year().equals(latestYear.computeIfAbsent(program, ignored -> s.year()))) continue;
            var key = s.flags().contains("POSSIBLE_SAME_POOL")
                    ? new GroupKey(null, new Pool(row.schoolId(), s.year(), s.examCombo(), s.minScore(), s.medianScore(), s.admittedCount()))
                    : new GroupKey(s.id(), null);
            groups.computeIfAbsent(key, ignored -> new ArrayList<>()).add(row);
        }
        return List.copyOf(groups.values());
    }

    private static Item item(ScoreStatisticVO row, Range score408, Range total) {
        boolean conflict = row.flags().stream().anyMatch(CONFLICT_FLAGS::contains);
        return new Item(row, degreeOf(row.majorCode()), conflict, row.admittedCount() < 5,
                conflict ? null : metric(row.retestLine(), score408, total),
                conflict ? null : metric(row.minScore(), score408, total),
                conflict ? null : metric(row.medianScore(), score408, total));
    }

    private static Metric metric(Double threshold, Range score408, Range total) {
        if (threshold == null || score408 == null) return null;
        if (total != null) return new Metric(shift(total, -threshold), false);
        var required = new Range(Math.max(0, threshold - score408.upper()), Math.max(0, threshold - score408.lower()));
        return new Metric(required, required.upper() > OTHER_SUBJECTS_MAXIMUM);
    }

    private static DegreeType degreeOf(String majorCode) {
        if ("081200".equals(majorCode)) return DegreeType.academic;
        if ("085404".equals(majorCode)) return DegreeType.professional;
        return null;
    }

    private static Range point(double score) { return new Range(score, score); }
    private static Range shift(Range range, double points) {
        return new Range(range.lower() + points, range.upper() + points);
    }
}
