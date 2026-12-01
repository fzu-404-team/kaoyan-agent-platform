package com.kaoyan.service;

import com.kaoyan.dto.response.AdmissionMetricsVO;
import org.junit.jupiter.api.Test;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

/** Mirrors kaoyan-agent/tests/test_review_p2.py COMPOUND / SINGLE verbatim. */
class AdmissionCompoundTest {
    static final List<String> COMPOUND = List.of(
        "查询北京大学招生信息并解释TCP可靠传输",
        "给我北京大学招生官网链接，并安排3天复习计划",
        "查询北京大学招生信息，再推荐几所类似院校",
        "查询北京大学招生目录，顺便做几道TCP题");
    static final List<String> SINGLE = List.of(
        "查询北京大学招生信息",
        "给我北京大学招生官网链接",
        "查询北京大学统计学专业招生信息",
        "查询北京大学计算机组成原理方向招生目录",
        "推荐南京审计大学并给我招生网址");

    @Test void detectsTheSameCompoundTurnsAsPython() {
        for (String query : COMPOUND) assertTrue(AdmissionLinksValidator.compound(query), query);
        for (String query : SINGLE) assertFalse(AdmissionLinksValidator.compound(query), query);
    }

    @Test void compoundLookupClarifiesWithoutParameters() {
        for (String query : List.of(COMPOUND.get(0), COMPOUND.get(2), COMPOUND.get(3))) {
            var plan = SchoolCatalogService.plan(query);
            assertEquals(AdmissionLinksValidator.SPLIT, plan.get("clarification"), query);
            assertNull(plan.get("schoolLookup"), query);
            assertDoesNotThrow(() -> SchoolCatalogService.validatePlan(plan, query));
        }
        // Link requests are planned by Python; a CHAT clarification passes the link validator.
        assertNull(SchoolCatalogService.plan(COMPOUND.get(1)));
        var chat = new java.util.HashMap<String, Object>(java.util.Map.of("action", "CHAT", "clarification", AdmissionLinksValidator.SPLIT));
        assertDoesNotThrow(() -> AdmissionLinksValidator.validatePlan(chat, COMPOUND.get(1)));
        var single = SchoolCatalogService.plan(SINGLE.get(0));
        assertNull(single.get("clarification"));
        assertNotNull(single.get("schoolLookup"));
    }

    @Test void enrollmentLookupChecksTheOfficialMetricBeforeSearching() {
        var plan = SchoolCatalogService.plan("南京大学2027年085404招生人数是多少？");
        assertEquals("SCHOOL_LOOKUP", plan.get("action"));
        assertNull(plan.get("clarification"));
        var metric = new AdmissionMetricsVO.Metric(2027, 27, AdmissionMetricsVO.Status.OFFICIAL,
                "test", "合成统考口径", AdmissionMetricsVO.Basis.ORDINARY_EXAM, null, List.of());
        var complete = new AdmissionMetricsVO("合成学院", null, null, null, metric, null);
        assertFalse(SchoolCatalogService.needsPublicSupplement(plan,
                Map.of("schoolCatalog", Map.of("details", List.of(Map.of("admissionMetrics", complete))))));
        assertTrue(SchoolCatalogService.needsPublicSupplement(plan,
                Map.of("schoolCatalog", Map.of("details", List.of(Map.of("enrollmentCount", 27))))));
    }
}
