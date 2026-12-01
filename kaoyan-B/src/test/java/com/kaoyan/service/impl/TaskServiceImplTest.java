package com.kaoyan.service.impl;

import com.kaoyan.common.ApiException;
import com.kaoyan.config.AgentProperties;
import com.kaoyan.dto.agent.AgentResponse;
import com.kaoyan.entity.Question;
import com.kaoyan.entity.Task;
import com.kaoyan.entity.PracticeRecord;
import com.kaoyan.feign.AgentFeignClient;
import com.kaoyan.mapper.*;
import com.kaoyan.service.ResultResourceLinks;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.baomidou.mybatisplus.core.MybatisConfiguration;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class TaskServiceImplTest {
    AgentFeignClient agent = mock(AgentFeignClient.class);
    PracticeRecordMapper records = mock(PracticeRecordMapper.class);
    TaskMapper tasks = mock(TaskMapper.class);
    QuestionMapper questions = mock(QuestionMapper.class);
    TaskServiceImpl service;
    TaskStore store;

    @BeforeEach void setup() {
        var assistant = new MapperBuilderAssistant(new MybatisConfiguration(), "test");
        assistant.setCurrentNamespace("test");
        TableInfoHelper.initTableInfo(assistant, Task.class);
        TableInfoHelper.initTableInfo(assistant, PracticeRecord.class);
        TableInfoHelper.initTableInfo(assistant, Question.class);
        var users = mock(UserMapper.class);
        var user = new com.kaoyan.entity.User(); user.setId(1L);
        when(users.selectById(1L)).thenReturn(user);
        store = new TaskStore(tasks, new AgentProperties());
        service = spy(new TaskServiceImpl(agent, new AgentProperties(), users, records, store,
            new WrongQuestionTutorContext(records, tasks),
            new com.kaoyan.service.ReferenceSourcePolicy(new AgentProperties(), new com.fasterxml.jackson.databind.ObjectMapper()),
            new ResultResourceLinks(mock(DocumentMapper.class), questions, mock(SchoolMapper.class))));
        ReflectionTestUtils.setField(service, "baseMapper", tasks);
        when(tasks.insert(any(Task.class))).thenReturn(1);
        when(tasks.updateById(any(Task.class))).thenReturn(1);
    }

    @Test void malformedInputDoesNotCreateTaskOrCallAgent() {
        for (var input : List.<Map<String,Object>>of(Map.of(), Map.of("query", 12), Map.of("query", " "),
                Map.of("query", "q", "userId", 2), Map.of("query", "q".repeat(8001)))) {
            assertEquals(400, assertThrows(ApiException.class, () -> service.submit(1L, "KNOWLEDGE_QA", input)).getHttpStatus());
        }
        assertThrows(ApiException.class, () -> service.submit(1L, "invented", Map.of("query", "q")));
        verify(tasks, never()).insert(any(Task.class)); verifyNoInteractions(agent);
    }

    @Test void foreignOrMissingSessionRejectedBeforeTaskCreation() {
        when(records.selectList(any())).thenReturn(List.of());
        assertEquals(404, assertThrows(ApiException.class,
            () -> service.submit(1L, "PRACTICE_SUMMARY", Map.of("sessionId", "foreign"))).getHttpStatus());
        verify(tasks, never()).insert(any(Task.class)); verifyNoInteractions(agent);
    }

    @Test void incompleteSessionRejected() {
        var record = new PracticeRecord(); record.setGradingStatus("valid"); record.setQuestionId(3L);
        when(records.selectList(any())).thenReturn(List.of(record));
        assertEquals(409, assertThrows(ApiException.class,
            () -> service.submit(1L, "PRACTICE_SUMMARY", Map.of("sessionId", "session-1"))).getHttpStatus());
        verifyNoInteractions(agent);
    }

    @Test void successfulResultSavedAndResponseIdentityChecked() {
        when(agent.chat(anyString(), any())).thenAnswer(call -> response(
            ((com.kaoyan.dto.agent.AgentRequest) call.getArgument(1)).getTaskId(), Map.of("answer", "mock answer")));
        var saved = service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "进程是什么"));
        assertEquals("SUCCESS", saved.getStatus());
        assertEquals("mock answer", saved.getResultPayload().get("answer"));
        verify(tasks).updateById(saved);
        doReturn(response("someone-else", Map.of("answer", "mock"))).when(agent).chat(anyString(), any());
        assertEquals("FAILED", service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q")).getStatus());
    }

    @Test void rejectsMalformedClarificationOptions() {
        var task = new Task(); task.setId("test"); task.setTaskType("KNOWLEDGE_QA");
        var valid = response("test", Map.of("answer", "补充", "clarificationOptions", List.of(Map.of("label", "选择", "reply", "补充说明"))));
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task, valid));
        var invalid = response("test", Map.of("answer", "补充", "clarificationOptions", List.of(Map.of("label", "选择", "reply", " "))));
        assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task, invalid));
    }

    @Test void relatedQuestionsAreOptionalAndMustMatchTheStrictItemSchema() {
        var task = new Task(); task.setId("test"); task.setTaskType("KNOWLEDGE_QA");
        var valid = Map.of("questionId", 3_000_000_000L, "version", 1, "title", "题".repeat(4000));
        var second = Map.of("questionId", 1, "version", 2, "title", "第二题");
        for (var items : List.of(List.of(), List.of(valid, second))) {
            assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task,
                    response("test", Map.of("answer", "解释", "relatedQuestions", items))));
        }
        for (Object invalid : List.of(valid, List.of(valid, second, second), List.of("题目"),
                List.of(Map.of("questionId", 0, "version", 1, "title", "题")),
                List.of(Map.of("questionId", 1, "version", -1, "title", "题")),
                List.of(Map.of("questionId", 1.0, "version", 1, "title", "题")),
                List.of(Map.of("questionId", 1, "version", "1", "title", "题")),
                List.of(Map.of("questionId", 1, "version", 1, "title", " ")),
                List.of(Map.of("questionId", 1, "version", 1, "title", "题".repeat(4001))),
                List.of(Map.of("questionId", 1, "version", 1, "title", "题", "answer", "A")))) {
            assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task,
                    response("test", Map.of("answer", "解释", "relatedQuestions", invalid))), invalid.toString());
        }
    }

    @Test void synchronousResultDiscardsForgedLinksAndSavesOnlyRecheckedQuestionLinks() {
        var question = new Question();
        question.setId(91L);
        question.setActive(1);
        question.setReviewStatus("APPROVED");
        question.setVersion(4);
        when(questions.selectList(any())).thenReturn(List.of(question));
        var related = List.of(Map.of("questionId", 91, "version", 4, "title", "相关题目"));
        var json = new com.fasterxml.jackson.databind.ObjectMapper();
        when(agent.chat(anyString(), any())).thenAnswer(call -> {
            var request = (com.kaoyan.dto.agent.AgentRequest) call.getArgument(1);
            String release = "rag-v1-1234567890abcdef";
            return json.convertValue(Map.of("taskId", request.getTaskId(), "status", "SUCCESS", "releaseId", release,
                    "references", List.of(), "result", Map.of("answer", "解释", "outcome", "COMPLETED",
                            "resolvedTaskType", "KNOWLEDGE_QA", "explanationMode", "rules", "releaseId", release,
                            "relatedQuestions", related, "resourceLinks", List.of(Map.of("type", "document", "id", 99)))),
                    AgentResponse.class);
        });
        var saved = service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "相关知识点"));
        assertEquals("SUCCESS", saved.getStatus());
        assertEquals(related, saved.getResultPayload().get("relatedQuestions"));
        assertEquals(List.of(Map.of("type", "question", "id", 91L, "title", "相关题目")),
                saved.getResultPayload().get("resourceLinks"));
        verify(tasks).updateById(saved);

        when(questions.selectList(any())).thenReturn(List.of());
        var noMatches = service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "相关知识点"));
        assertEquals("SUCCESS", noMatches.getStatus());
        assertFalse(noMatches.getResultPayload().containsKey("resourceLinks"));
    }

    @Test void candidateEvidenceLevelsAndScoreHistoryWithoutCitations() {
        var task = new Task(); task.setId("test"); task.setTaskType("KNOWLEDGE_QA");
        java.util.function.Function<Map<String, Object>, AgentResponse> with = candidate ->
            response("test", Map.of("answer", "候选", "candidates", List.of(candidate)));
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task,
            with.apply(Map.of("programId", "score-1", "sourceIds", List.of(), "evidenceLevel", "SCORE_HISTORY"))));
        for (Map<String, Object> invalid : List.of(
                Map.<String, Object>of("programId", "p", "sourceIds", List.of(), "evidenceLevel", "USER_APPROVED"),
                Map.<String, Object>of("programId", "p", "sourceIds", List.of()),
                Map.<String, Object>of("programId", "p", "sourceIds", List.of(), "evidenceLevel", "GUESSED")))
            assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task, with.apply(invalid)));
    }

    @SuppressWarnings("unchecked")
    @Test void fallbackReasonMustBeKnownAndOnlyOnDowngradedResults() {
        var task = new Task(); task.setId("test"); task.setTaskType("KNOWLEDGE_QA");
        var fallback = response("test", Map.of("answer", "来源摘要", "fallbackReason", "TIMEOUT"));
        ((Map<String, Object>) fallback.getResult()).put("explanationMode", "fallback");
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task, fallback));
        ((Map<String, Object>) fallback.getResult()).put("fallbackReason", "provider said: quota");
        assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task, fallback));
        // The helper's explanationMode is rules: a reason there is inconsistent.
        var rules = response("test", Map.of("answer", "规则", "fallbackReason", "TIMEOUT"));
        assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task, rules));
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task, response("test", Map.of("answer", "旧结果"))));
    }

    @Test void invalidResultAndExceptionsBecomeSanitizedSavedFailures() {
        when(agent.chat(anyString(), any())).thenAnswer(call -> response(
            ((com.kaoyan.dto.agent.AgentRequest) call.getArgument(1)).getTaskId(), "not-an-object"));
        assertEquals("FAILED", service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q")).getStatus());
        doThrow(new RuntimeException("private-upstream-detail")).when(agent).chat(anyString(), any());
        var saved = service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q"));
        assertEquals("FAILED", saved.getStatus());
        assertFalse(saved.getErrorMessage().contains("private-upstream-detail"));
        verify(tasks, times(2)).updateById(any(Task.class));
    }

    @Test void foreignTaskLooksLikeMissingTask() {
        var task = new Task(); task.setUserId(2L);
        doReturn(task).when(service).getById("private");
        assertEquals(404, assertThrows(ApiException.class, () -> service.detail(1L, "private")).getHttpStatus());
    }

    @Test void savedDailyAndMinuteCountsBlockCallsBeforeCreatingMoreTasks() {
        when(tasks.countForUserSince(eq(1L), any())).thenReturn(30L);
        assertEquals(429, assertThrows(ApiException.class,
                () -> service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q"))).getHttpStatus());
        when(tasks.countForUserSince(eq(1L), any())).thenReturn(0L, 6L);
        assertEquals(429, assertThrows(ApiException.class,
                () -> service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q"))).getHttpStatus());
        verify(tasks, never()).insert(any(Task.class));
        verifyNoInteractions(agent);
    }

    @Test void utcDayCutoffIsConvertedToTheStoredLocalDateTimeZone() {
        var clock = java.time.Clock.fixed(java.time.Instant.parse("2026-10-14T00:30:00Z"), java.time.ZoneId.of("Asia/Shanghai"));
        ReflectionTestUtils.setField(store, "clock", clock);
        when(agent.chat(anyString(), any())).thenReturn(response("task-1", Map.of("answer", "mock")));
        service.submit(1L, "KNOWLEDGE_QA", Map.of("query", "q"));
        verify(tasks).countForUserSince(1L, java.time.LocalDateTime.parse("2026-10-14T08:00:00"));
        verify(tasks).countForUserSince(1L, java.time.LocalDateTime.parse("2026-10-14T08:29:00"));
    }

    /** score-match-v1 (2026-11-19): tier fields are checked like any other agent output. */
    @Test void scoreMatchAndScoreFilterMustFollowTheRule() {
        var task = new Task(); task.setId("test"); task.setTaskType("KNOWLEDGE_QA");
        java.util.function.Function<Map<String, Object>, Map<String, Object>> match = changes -> {
            var value = new java.util.HashMap<String, Object>(Map.of("ruleVersion", "score-match-v1", "tier", "MATCH",
                "statYear", 2026, "college", "计算机学院", "examCombo", "11408", "minScore", 300,
                "medianScore", 330, "gapToMin", 20));
            value.putAll(changes);
            return value;
        };
        java.util.function.BiFunction<Map<String, Object>, Map<String, Object>, AgentResponse> with = (scoreMatch, filter) -> {
            var candidate = Map.<String, Object>of("programId", "score-1", "sourceIds", List.of(), "evidenceLevel",
                "SCORE_HISTORY", "college", "计算机学院", "year", 2026, "scoreMatch", scoreMatch);
            var body = new java.util.HashMap<String, Object>(Map.of("answer", "候选", "candidates", List.of(candidate)));
            if (filter != null) body.put("scoreFilter", filter);
            return response("test", body);
        };
        var counts = Map.<String, Object>of("comparable", 3, "below", 1, "noData", 0, "comboMismatch", 2);
        var filter = Map.<String, Object>of("ruleVersion", "score-match-v1", "examCombo", "11408", "counts", counts,
            "notice", "往年分数不代表今年分数线");
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task, with.apply(match.apply(Map.of()), filter)));
        assertDoesNotThrow(() -> TaskServiceImpl.validateResponse(task,
            with.apply(match.apply(Map.of("retestLine", 298.5, "gapToMin", -12)), null)));
        for (var invalid : List.<Map<String, Object>>of(Map.of("tier", "BELOW"), Map.of("ruleVersion", "v2"),
                Map.of("statYear", 2025), Map.of("college", "其他学院"), Map.of("minScore", 340),
                Map.of("medianScore", 501), Map.of("examCombo", "33408"), Map.of("retestLine", "300")))
            assertThrows(IllegalStateException.class,
                () -> TaskServiceImpl.validateResponse(task, with.apply(match.apply(invalid), null)), invalid.toString());
        for (var badCounts : List.<Map<String, Object>>of(Map.of("comparable", -1, "below", 0, "noData", 0, "comboMismatch", 0),
                Map.of("comparable", 1, "below", 0, "noData", 0)))
            assertThrows(IllegalStateException.class, () -> TaskServiceImpl.validateResponse(task,
                with.apply(match.apply(Map.of()), Map.of("ruleVersion", "score-match-v1", "examCombo", "11408",
                    "counts", badCounts, "notice", "x"))));
    }

    @Test void formScoreIsForwardedAsScoreQueryButNeverStored() {
        var captured = new java.util.concurrent.atomic.AtomicReference<com.kaoyan.dto.agent.AgentRequest>();
        when(agent.chat(anyString(), any())).thenAnswer(call -> {
            var request = (com.kaoyan.dto.agent.AgentRequest) call.getArgument(1);
            captured.set(request);
            var response = response(request.getTaskId(), Map.of("answer", "候选"));
            @SuppressWarnings("unchecked") var body = (Map<String, Object>) response.getResult();
            body.put("resolvedTaskType", "SCHOOL_RECOMMEND");
            return response;
        });
        var task = service.submit(1L, "SCHOOL_RECOMMEND",
            Map.of("query", "按分数推荐", "mockScore", Map.of("total", 320, "examCombo", "11408")));
        assertEquals("SUCCESS", task.getStatus());
        assertEquals(Map.of("total", 320, "examCombo", "11408"), captured.get().getScoreQuery());
        assertFalse(task.getInputPayload().containsKey("mockScore"));
        service.submit(1L, "SCHOOL_RECOMMEND", Map.of("query", "普通推荐"));
        assertNull(captured.get().getScoreQuery());
    }

    private AgentResponse response(String id, Object result) {
        var r = new AgentResponse(); r.setTaskId(id); r.setStatus("SUCCESS");
        r.setReleaseId("rag-v1-1234567890abcdef"); r.setReferences(List.of());
        if (result instanceof Map<?, ?> map) {
            var body = new java.util.HashMap<String,Object>();
            map.forEach((key, value) -> body.put(key.toString(), value));
            body.put("outcome", "UNSUPPORTED"); body.put("resolvedTaskType", "KNOWLEDGE_QA");
            body.put("releaseId", r.getReleaseId()); body.put("explanationMode", "rules");
            r.setResult(body);
        } else r.setResult(result);
        return r;
    }
}
