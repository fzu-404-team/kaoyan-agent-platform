package com.kaoyan.learning;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.kaoyan.feign.AgentFeignClient;
import com.kaoyan.security.JwtService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.stream.StreamSupport;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {
        "spring.datasource.driver-class-name=org.h2.Driver",
        "spring.datasource.url=jdbc:h2:mem:estimates;MODE=MySQL;DB_CLOSE_DELAY=-1;NON_KEYWORDS=USER,YEAR",
        "spring.datasource.username=sa", "spring.datasource.password=", "spring.sql.init.mode=always",
        "spring.sql.init.schema-locations=classpath:schema-test.sql,classpath:schema-practice.sql,"
                + "classpath:schema-learning-test.sql,classpath:schema-school-test.sql,classpath:schema-school-score-test.sql",
        "jwt.secret=test-only-jwt-key-at-least-32-characters", "kaoyan.agent.internal-key=test-only-internal-key-12345",
        "kaoyan.estimate.enabled=true"
})
@AutoConfigureMockMvc
@Transactional
class EstimateIntegrationTest {
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired ObjectMapper json;
    @Autowired JwtService jwt;
    @Autowired EstimateRules rules;
    @MockitoBean StringRedisTemplate redis;
    @MockitoBean AgentFeignClient agent;

    @Test void practiceSnapshotOnlyUsesCurrentIndependentEvidenceAndRespectsInventory() throws Exception {
        String student = login();
        String other = login();
        long owner = owner(student);
        var at = ManagedPracticeService.now();
        for (int i = 1; i <= 6; i++) {
            question(i, "进程管理", "APPROVED", 1);
            attempt(owner, i, "操作系统", "进程管理", at.minusHours(1), "valid", 0);
        }
        attempt(owner, 1, "操作系统", "进程管理", at.minusMinutes(1), "valid", 0); // Duplicate.
        attempt(owner, 7, "操作系统", "进程管理", at.minusMinutes(1), "valid", 1);
        attempt(owner, 8, "操作系统", "进程管理", at.minusMinutes(1), "withdrawn", 0);
        attempt(owner, 9, "操作系统", "进程管理", at.minusMinutes(1), "valid", null);
        // 单条30天前的作答加权为0.5，低于演示门槛1及正式门槛5，用于覆盖“未达标章节”。
        attempt(owner, 20, "计算机网络", "IPv4地址", at.minusDays(30), "valid", 0);
        question(30, "进程管理", "APPROVED", 1);
        question(31, "进程管理", "PENDING_REVIEW", 1);
        question(32, "进程管理", "APPROVED", 0);
        question(33, "进程管理", "APPROVED", 1);
        jdbc.update("INSERT INTO question_version(question_id,version,snapshot_json,withdrawn,created_at) "
                + "VALUES (33,1,'{}',1,CURRENT_TIMESTAMP)");

        var result = estimate(student);
        var processes = chapter(result, "进程管理");
        assertEquals(6, processes.path("independentSamples").asInt());
        assertTrue(processes.path("covered").asBoolean());
        assertEquals(1, processes.path("availableQuestions").asInt());
        assertEquals(1, processes.path("recommendedQuestions").asInt());
        assertTrue(processes.path("inventoryLimit").asBoolean());
        assertEquals(49, result.path("unallocatedQuestions").asInt());
        assertEquals(0.5, chapter(result, "网络层").path("weightedSamples").asDouble(), 0.001);
        assertFalse(chapter(result, "网络层").path("covered").asBoolean());
        assertTrue(result.path("score").path("range").isObject());
        assertTrue(result.path("score").path("point").isNull());
        assertEquals(processes.path("weight").asDouble() / 150, result.path("score").path("coverage").asDouble(), 1e-10);

        var unrelated = estimate(other);
        assertEquals(0, unrelated.path("score").path("coverage").asDouble());
        assertTrue(unrelated.path("score").path("range").isNull());
        assertEquals(7, chapter(unrelated, "进程管理").path("availableQuestions").asInt());
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM learning_profile", Integer.class));

        jdbc.update("INSERT INTO school(id,name,province) VALUES (1,'部分覆盖测试大学','广东')");
        addScore(1, 1, "085404", "计算机技术", 2026, "22408", 300, 315, 390, "[]");
        var input = Map.of("examCombo", "22408", "scoreSource", "ESTIMATE");
        var compared = call(post("/api/schools/score-comparisons"), student, input, 200);
        assertEquals("OTHER_SUBJECTS_REQUIRED", compared.path("mode").asText());
        var scenario = compared.path("score408");
        var requirement = compared.path("groups").get(0).path("items").get(0).path("median").path("range");
        assertEquals(390 - scenario.path("upper").asDouble(), requirement.path("lower").asDouble(), 1e-10);
        assertEquals(390 - scenario.path("lower").asDouble(), requirement.path("upper").asDouble(), 1e-10);
        assertEquals("NO_408_SCORE", call(post("/api/schools/score-comparisons"), other, input, 200).path("mode").asText());
        verifyNoInteractions(agent);
    }

    @Test void completeCoverageAllowsAPointAndRejectsInvalidRequests() throws Exception {
        String student = login();
        long owner = owner(student);
        var at = ManagedPracticeService.now().minusMinutes(1);
        int id = 1000;
        for (var chapter : rules.chapters) {
            String point = chapter.keywords().stream()
                    .filter(keyword -> chapter.equals(rules.chapterOf(chapter.key().subject(), keyword))).findFirst().orElseThrow();
            for (int i = 0; i < 6; i++) attempt(owner, id++, chapter.key().subject(), point, at, "valid", 0);
        }
        var score = estimate(student).path("score");
        assertEquals(1, score.path("coverage").asDouble());
        assertFalse(score.path("lowCoverage").asBoolean());
        assertTrue(score.path("point").isNumber());
        assertTrue(score.path("range").path("upper").asDouble() <= 150);
        call(get("/api/learning/estimate").param("questionCount", "201"), student, null, 400);
        call(get("/api/learning/estimate"), null, null, 401);
        call(post("/api/schools/score-comparisons"), student, Map.of("examCombo", "22408", "scoreSource", "MOCK"), 400);
        call(post("/api/schools/score-comparisons"), student,
                Map.of("examCombo", "22408", "scoreSource", "MOCK", "mock408", 151), 400);
        call(post("/api/schools/score-comparisons"), student,
                Map.of("examCombo", "22408", "scoreSource", "ESTIMATE", "ownerId", owner), 400);
    }

    @Test void comparePreservesSourceRowsAndUsesTotalScoreOrReverseRequirement() throws Exception {
        String student = login();
        jdbc.update("INSERT INTO school(id,name,province) VALUES (1,'测试大学','广东'),(2,'另一大学','北京')");
        addScore(1, 1, "085404", "计算机技术", 2025, "22408", 315, 330, 380, "[]");
        addScore(2, 1, "085404", "计算机技术", 2026, "22408", 320, 330, 389, "[\"POSSIBLE_SAME_POOL\"]");
        addScore(3, 1, "085404", "计算机技术", 2026, "22408", null, 331, 390, "[]");
        addScore(4, 1, "081200", "计算机科学与技术", 2026, "22408", 325, 330, 389, "[\"POSSIBLE_SAME_POOL\"]");
        addScore(5, 1, "085410", "人工智能", 2026, "22408", 315, 370, 360, "[\"MIN_ABOVE_MEDIAN\"]");
        addScore(6, 2, "085404", "计算机技术", 2026, "11408", 315, 340, 375, "[]");

        var input = new LinkedHashMap<String, Object>(Map.of("examCombo", "22408", "scoreSource", "MOCK",
                "mock408", 100, "politics", 65, "english", 65, "math", 100, "pageSize", 2));
        var result = call(post("/api/schools/score-comparisons"), student, input, 200);
        assertEquals("DIFFERENCE", result.path("mode").asText());
        assertEquals(330, result.path("totalScore").path("lower").asDouble());
        assertEquals(3, result.path("total").asInt());
        assertEquals(2, result.path("groups").size());
        var samePool = StreamSupport.stream(result.path("groups").spliterator(), false)
                .filter(group -> group.path("possibleSamePool").asBoolean()).findFirst().orElseThrow();
        assertEquals(2, samePool.path("items").size());
        assertEquals(-59, samePool.path("items").get(0).path("median").path("range").path("lower").asDouble());
        input.put("pageNum", 2);
        result = call(post("/api/schools/score-comparisons"), student, input, 200);
        assertEquals(1, result.path("groups").size());

        input.put("pageNum", 1);
        input.put("schoolId", 1);
        input.put("degreeType", "professional");
        input.put("province", "广东");
        input.put("mock408", 30);
        input.remove("math");
        result = call(post("/api/schools/score-comparisons"), student, input, 200);
        assertEquals("OTHER_SUBJECTS_REQUIRED", result.path("mode").asText());
        assertEquals(2, result.path("total").asInt());
        var items = StreamSupport.stream(result.path("groups").spliterator(), false)
                .flatMap(group -> StreamSupport.stream(group.path("items").spliterator(), false)).toList();
        assertTrue(items.stream().allMatch(item -> item.path("statistic").path("year").asInt() == 2026));
        var missing = items.stream().filter(item -> item.path("statistic").path("id").asInt() == 3).findFirst().orElseThrow();
        assertTrue(missing.path("retest").isNull());
        assertEquals(360, missing.path("median").path("range").path("upper").asDouble());
        assertTrue(missing.path("median").path("exceedsOtherSubjectsMaximum").asBoolean());

        input.put("majorCode", "085410");
        input.remove("degreeType");
        result = call(post("/api/schools/score-comparisons"), student, input, 200);
        var conflict = result.path("groups").get(0).path("items").get(0);
        assertTrue(conflict.path("conflict").asBoolean());
        assertTrue(conflict.path("median").isNull());
        assertEquals(360, conflict.path("statistic").path("medianScore").asDouble());
        input.put("scoreSource", "ESTIMATE");
        input.remove("mock408");
        result = call(post("/api/schools/score-comparisons"), student, input, 200);
        assertEquals("NO_408_SCORE", result.path("mode").asText());
        assertEquals(1, result.path("total").asInt());
        assertEquals(0, jdbc.queryForObject("SELECT COUNT(*) FROM task", Integer.class));
        verifyNoInteractions(agent);
    }

    private JsonNode estimate(String student) throws Exception {
        return call(get("/api/learning/estimate"), student, null, 200);
    }

    private static JsonNode chapter(JsonNode result, String name) {
        return StreamSupport.stream(result.path("chapters").spliterator(), false)
                .filter(chapter -> name.equals(chapter.path("chapter").asText())).findFirst().orElseThrow();
    }

    private String login() throws Exception {
        var account = Map.of("username", "est" + UUID.randomUUID().toString().substring(0, 12).replace("-", ""),
                "password", "isolated-test-password");
        call(post("/api/auth/register"), null, account, 200);
        return call(post("/api/auth/login"), null, account, 200).path("accessToken").asText();
    }

    private long owner(String token) {
        return Long.parseLong(jwt.parse(token).getSubject());
    }

    private JsonNode call(MockHttpServletRequestBuilder request, String token, Object body, int expected) throws Exception {
        if (token != null) request.header("Authorization", "Bearer " + token);
        if (body != null) request.contentType("application/json").content(json.writeValueAsString(body));
        String response = mvc.perform(request).andExpect(status().is(expected)).andReturn().getResponse().getContentAsString();
        return json.readTree(response).path("data");
    }

    private void question(long id, String point, String review, int active) {
        jdbc.update("INSERT INTO question(id,subject,knowledge_point,review_status,active,question_type,version)"
                + " VALUES (?,'操作系统',?,?,?,'SINGLE_CHOICE',1)", id, point, review, active);
    }

    private void attempt(long owner, long question, String subject, String point, LocalDateTime at, String status, Integer hint) throws Exception {
        var snapshot = Map.of("id", question, "version", 1, "answer", "B", "content", "测试", "subject", subject,
                "knowledgePoint", point, "difficulty", "EASY", "questionType", "SINGLE_CHOICE");
        jdbc.update("INSERT INTO practice_record(user_id,session_id,question_id,grading_status,is_correct,question_snapshot,answered_at)"
                + " VALUES (?,'test-batch',?,?,1,?,?)", owner, question, status, json.writeValueAsString(snapshot), at);
        if (hint != null) jdbc.update("INSERT INTO practice_session_item(record_id,session_id,hint_level,submitted_at)"
                + " VALUES ((SELECT MAX(id) FROM practice_record),'test-batch',?,?)", hint, at);
    }

    private void addScore(long id, long schoolId, String code, String major, int year, String combo,
                          Integer retest, int minimum, int median, String flags) {
        jdbc.update("""
                INSERT INTO school_score_statistic(id,school_id,college,major_code,major_name,stat_year,exam_combo,
                    retest_line,min_score,median_score,admitted_count,review_status,flags_json,source_json,row_key)
                VALUES(?,?,'计算机学院',?,?,?,?,?,?,?,20,'USER_APPROVED',?,'{}',?)
                """, id, schoolId, code, major, year, combo, retest, minimum, median, flags, String.format("%064d", id));
    }
}
