package com.kaoyan.learning;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ClassPathResource;

import static org.junit.jupiter.api.Assertions.*;

class EstimateRulesTest {
    @Test void everyYearAndWeightedAverageNormalizeTo150() throws Exception {
        var json = new ObjectMapper();
        var rules = new EstimateRules(json);
        assertEquals(27, rules.chapters.size());
        assertEquals(150, rules.chapters.stream().mapToDouble(EstimateRules.Chapter::weight).sum(), 1e-10);
        assertEquals("进程管理", rules.chapters.get(0).key().name());
        assertEquals(14.80934209195, rules.chapters.get(0).weight(), 1e-10);
        ObjectNode exam;
        try (var stream = new ClassPathResource("exam-analysis-408.json").getInputStream()) {
            exam = (ObjectNode) json.readTree(stream);
        }
        for (int year = 0; year < exam.path("years").size(); year++) {
            var single = exam.deepCopy();
            keepYear((ArrayNode) single.path("years"), year);
            for (var subject : single.path("subjects")) {
                keepYear((ArrayNode) single.path("subjectTrend").path(subject.asText()), year);
                for (var chapter : single.path("chapters").path(subject.asText())) {
                    keepYear((ArrayNode) chapter.path("scores"), year);
                }
            }
            assertEquals(150, EstimateRules.weights(single, 6).values().stream().mapToDouble(Double::doubleValue).sum(), 1e-10);
        }
    }

    @Test void chapterMappingUsesTheSharedKeywordsAndSubject() throws Exception {
        var rules = new EstimateRules(new ObjectMapper());
        assertEquals("网络层", rules.chapterOf("计算机网络", "IPv4地址").key().name());
        assertNull(rules.chapterOf("操作系统", "IPv4地址"));
        assertNull(rules.chapterOf("操作系统", "没有映射的测试知识点"));
    }

    private static void keepYear(ArrayNode values, int index) {
        var selected = values.get(index);
        values.removeAll().add(selected);
    }
}
