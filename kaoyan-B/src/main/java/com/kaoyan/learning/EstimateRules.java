package com.kaoyan.learning;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Validated estimate parameters, normalized exam weights, and the shared chapter mapping. */
@Component
@ConditionalOnProperty(name = "kaoyan.estimate.enabled", havingValue = "true")
public class EstimateRules {
    static final int MAX_SCORE = 150;

    record Parameters(String version, double examHalfLifeYears, double practiceHalfLifeDays,
                      int minimumWeightedSamples, double lowCoverageThreshold, double writtenGamma,
                      double practiceTimeConstant, double practiceMasteryCeiling) {
        Parameters {
            require("estimate-v1".equals(version) && examHalfLifeYears > 0 && practiceHalfLifeDays > 0
                    && minimumWeightedSamples > 0 && lowCoverageThreshold > 0 && lowCoverageThreshold <= 1
                    && writtenGamma >= 1 && practiceTimeConstant > 0
                    && practiceMasteryCeiling > 0 && practiceMasteryCeiling <= 1, "估分参数无效");
        }
    }

    record ChapterKey(String subject, String name) {}
    record Chapter(ChapterKey key, double weight, List<String> keywords) {}

    final Parameters parameters;
    final String dataVersion;
    final List<Chapter> chapters;

    public EstimateRules(ObjectMapper json) throws IOException, NoSuchAlgorithmException {
        var checksum = MessageDigest.getInstance("SHA-256");
        byte[] rules = readConfig("estimate-v1.json", checksum);
        var exam = json.readTree(readConfig("exam-analysis-408.json", checksum));
        var mapping = json.readTree(readConfig("exam-408-chapter-map.json", checksum));
        parameters = json.readValue(rules, Parameters.class);
        dataVersion = HexFormat.of().formatHex(checksum.digest());
        var weights = weights(exam, parameters.examHalfLifeYears());
        var mapped = new LinkedHashMap<ChapterKey, Chapter>();
        for (JsonNode row : mapping.path("chapters")) {
            var key = new ChapterKey(row.path("subject").asText(), row.path("chapter").asText());
            require(weights.containsKey(key) && !mapped.containsKey(key), "章节映射含未知或重复章节");
            var keywords = new ArrayList<String>();
            for (JsonNode keyword : row.path("keywords")) {
                require(keyword.isTextual() && !keyword.asText().isBlank(), "章节关键词无效");
                keywords.add(keyword.asText().toLowerCase(Locale.ROOT));
            }
            require(!keywords.isEmpty(), "章节缺少关键词");
            mapped.put(key, new Chapter(key, weights.get(key), List.copyOf(keywords)));
        }
        require(mapped.keySet().equals(weights.keySet()), "章节映射未覆盖考情配置");
        chapters = mapped.values().stream().sorted(Comparator.comparingDouble(Chapter::weight).reversed()
                .thenComparing(chapter -> chapter.key.subject).thenComparing(chapter -> chapter.key.name)).toList();
    }

    Chapter chapterOf(String subject, String point) {
        if (subject == null || point == null) return null;
        String text = point.toLowerCase(Locale.ROOT);
        int longest = 0;
        Chapter winner = null;
        for (Chapter chapter : chapters) {
            if (!chapter.key.subject.equals(subject)) continue;
            for (String keyword : chapter.keywords) {
                if (keyword.length() >= longest && text.contains(keyword)) {
                    if (keyword.length() > longest) winner = chapter;
                    else if (winner != chapter) winner = null;
                    longest = keyword.length();
                }
            }
        }
        return winner;
    }

    double scoreRate(double probability) {
        return (80 * probability + 70 * Math.pow(probability, parameters.writtenGamma)) / MAX_SCORE;
    }

    static Map<ChapterKey, Double> weights(JsonNode exam, double halfLife) {
        var years = exam.path("years");
        require(years.isArray() && !years.isEmpty(), "考情年份缺失");
        int count = years.size();
        int newestYear = years.get(count - 1).asInt();
        for (int i = 0; i < count; i++) {
            require(years.get(i).isIntegralNumber() && years.get(i).asInt() > (i == 0 ? 0 : years.get(i - 1).asInt()),
                    "考情年份无效");
        }
        var yearlyShares = new LinkedHashMap<ChapterKey, double[]>();
        var annualTotal = new double[count];
        var subjects = exam.path("subjects");
        require(subjects.isArray() && subjects.size() == 4, "考情须覆盖四科");
        for (JsonNode subjectNode : subjects) {
            var subject = subjectNode.asText();
            double[] trend = scores(exam.path("subjectTrend").path(subject), count);
            var subjectChapters = exam.path("chapters").path(subject);
            require(subjectChapters.isArray() && !subjectChapters.isEmpty(), "科目缺少考情章节");
            var subjectTotal = new double[count];
            var chapterScores = new LinkedHashMap<ChapterKey, double[]>();
            for (JsonNode chapter : subjectChapters) {
                var key = new ChapterKey(subject, chapter.path("name").asText());
                var values = scores(chapter.path("scores"), count);
                require(!key.name.isBlank() && chapterScores.putIfAbsent(key, values) == null
                        && !yearlyShares.containsKey(key), "考情章名无效或重复");
                for (int i = 0; i < count; i++) subjectTotal[i] += values[i];
            }
            for (int i = 0; i < count; i++) {
                require(subjectTotal[i] > 0 && trend[i] > 0, "考情科目年度总分无效");
                annualTotal[i] += trend[i];
                for (var values : chapterScores.values()) values[i] = values[i] / subjectTotal[i] * trend[i];
            }
            yearlyShares.putAll(chapterScores);
        }
        var yearWeights = new double[count];
        double totalWeight = 0;
        for (int i = 0; i < count; i++) {
            yearWeights[i] = Math.pow(0.5, (newestYear - years.get(i).asInt()) / halfLife);
            totalWeight += yearWeights[i];
        }
        var result = new LinkedHashMap<ChapterKey, Double>();
        for (var entry : yearlyShares.entrySet()) {
            double weight = 0;
            for (int i = 0; i < count; i++) weight += yearWeights[i] * entry.getValue()[i] * MAX_SCORE / annualTotal[i];
            result.put(entry.getKey(), weight / totalWeight);
        }
        return result;
    }

    private static double[] scores(JsonNode node, int count) {
        require(node.isArray() && node.size() == count, "考情分值与年份未对齐");
        double[] result = new double[count];
        for (int i = 0; i < count; i++) {
            JsonNode score = node.get(i);
            require(score.isNumber() && Double.isFinite(score.asDouble()) && score.asDouble() >= 0, "考情分值无效");
            result[i] = score.asDouble();
        }
        return result;
    }

    private static byte[] readConfig(String filename, MessageDigest checksum) throws IOException {
        try (var stream = new ClassPathResource(filename).getInputStream()) {
            byte[] bytes = stream.readAllBytes();
            checksum.update(bytes);
            checksum.update((byte) 0);
            return bytes;
        }
    }

    private static void require(boolean condition, String message) {
        if (!condition) throw new IllegalArgumentException(message);
    }
}
