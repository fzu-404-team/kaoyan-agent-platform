package com.kaoyan.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Pattern;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import com.kaoyan.entity.Document;
import com.kaoyan.entity.Question;
import com.kaoyan.entity.School;
import com.kaoyan.mapper.DocumentMapper;
import com.kaoyan.mapper.QuestionMapper;
import com.kaoyan.mapper.SchoolMapper;

/** Resolves public page links from current catalog data at result write time. */
@Service
@RequiredArgsConstructor
public class ResultResourceLinks {
    private static final int MAX_LINKS_PER_TYPE = 3;
    private static final int MAX_RELATED_QUESTIONS = 2;
    // Use the same ceiling as titles of existing upstream references.
    private static final int MAX_QUESTION_TITLE_LENGTH = 4000;
    // Python's Document.reference() labels knowledge citations as "【<来源标签> · 已核对出处】<原标题>"
    // (kaoyan-agent/retrieval.py); only that exact decoration is removed before matching stored titles.
    private static final Pattern VERIFIED_SOURCE_PREFIX = Pattern.compile("^【[^【】]{1,40} · 已核对出处】");

    private record DocumentSource(String title, String url) {}
    private record RelatedQuestion(long id, long version, String title) {}

    private final DocumentMapper documents;
    private final QuestionMapper questions;
    private final SchoolMapper schools;

    /** Validate the optional upstream list and reject any item outside its three-field schema. */
    public static void validateRelatedQuestions(Map<String, Object> result) {
        relatedQuestions(result);
    }

    /** Attach matching page links to a validated result before entering the result write transaction. */
    public void attachTo(Map<String, Object> result) {
        List<Map<String, Object>> links = new ArrayList<>();
        links.addAll(documentLinks(result.get("references")));
        links.addAll(questionLinks(relatedQuestions(result)));
        links.addAll(schoolLinks(result));
        if (!links.isEmpty()) {
            result.put("resourceLinks", links);
        }
    }

    private List<Map<String, Object>> documentLinks(Object rawReferences) {
        if (!(rawReferences instanceof List<?> references)) {
            return List.of();
        }
        Set<DocumentSource> sources = new LinkedHashSet<>();
        for (Object item : references) {
            if (item instanceof Map<?, ?> reference && reference.get("title") instanceof String title
                    && reference.get("url") instanceof String url) {
                sources.add(new DocumentSource(VERIFIED_SOURCE_PREFIX.matcher(title).replaceFirst(""), url));
            }
        }
        if (sources.isEmpty()) {
            return List.of();
        }
        var rows = documents.selectList(Wrappers.<Document>lambdaQuery()
                .select(Document::getId, Document::getTitle, Document::getSourceUrl, Document::getStatus)
                .eq(Document::getStatus, "PUBLISHED")
                .in(Document::getSourceUrl, sources.stream().map(DocumentSource::url).distinct().toList())
                .orderByAsc(Document::getId));
        // Java string equality also covers case and trailing spaces under MySQL collations.
        Map<DocumentSource, Document> matches = new LinkedHashMap<>();
        for (Document document : rows) {
            if ("PUBLISHED".equals(document.getStatus())) {
                matches.putIfAbsent(new DocumentSource(document.getTitle(), document.getSourceUrl()), document);
            }
        }
        return pageLinks(sources.stream().map(matches::get).filter(Objects::nonNull).toList(),
                "document", Document::getId, Document::getTitle);
    }

    private List<Map<String, Object>> questionLinks(List<RelatedQuestion> related) {
        if (related.isEmpty()) {
            return List.of();
        }
        var rows = questions.selectList(Wrappers.<Question>lambdaQuery()
                .select(Question::getId, Question::getVersion, Question::getActive, Question::getReviewStatus)
                .in(Question::getId, related.stream().map(RelatedQuestion::id).distinct().toList())
                .eq(Question::getActive, 1).eq(Question::getReviewStatus, "APPROVED"));
        Map<Long, Integer> versions = new LinkedHashMap<>();
        for (Question question : rows) {
            if ("APPROVED".equals(question.getReviewStatus()) && Integer.valueOf(1).equals(question.getActive())) {
                versions.put(question.getId(), question.getVersion());
            }
        }
        var matches = related.stream().filter(item -> {
            Integer version = versions.get(item.id());
            return version != null && version == item.version();
        }).toList();
        return pageLinks(matches, "question", RelatedQuestion::id, RelatedQuestion::title);
    }

    private List<Map<String, Object>> schoolLinks(Map<String, Object> result) {
        Set<String> names = new LinkedHashSet<>();
        for (String field : List.of("candidates", "unverifiedCandidates")) {
            if (result.get(field) instanceof List<?> candidates) {
                for (Object item : candidates) {
                    if (item instanceof Map<?, ?> candidate && candidate.get("school") instanceof String school) {
                        names.add(school);
                    }
                }
            }
        }
        if (names.isEmpty()) {
            return List.of();
        }
        var rows = schools.selectList(Wrappers.<School>lambdaQuery()
                .select(School::getId, School::getName).in(School::getName, names).orderByAsc(School::getId));
        Map<String, School> matches = new LinkedHashMap<>();
        for (School school : rows) {
            matches.putIfAbsent(school.getName(), school);
        }
        return pageLinks(names.stream().map(matches::get).filter(Objects::nonNull).toList(),
                "school", School::getId, School::getName);
    }

    private static <T> List<Map<String, Object>> pageLinks(List<T> matches, String type,
            Function<T, Long> id, Function<T, String> title) {
        Map<Long, Map<String, Object>> links = new LinkedHashMap<>();
        for (T match : matches) {
            Long resourceId = id.apply(match);
            links.putIfAbsent(resourceId, Map.of("type", type, "id", resourceId, "title", title.apply(match)));
            if (links.size() == MAX_LINKS_PER_TYPE) {
                break;
            }
        }
        return List.copyOf(links.values());
    }

    private static List<RelatedQuestion> relatedQuestions(Map<String, Object> result) {
        if (!result.containsKey("relatedQuestions")) {
            return List.of();
        }
        if (!(result.get("relatedQuestions") instanceof List<?> items) || items.size() > MAX_RELATED_QUESTIONS) {
            throw new IllegalStateException("Invalid related questions");
        }
        List<RelatedQuestion> related = new ArrayList<>();
        for (Object item : items) {
            if (!(item instanceof Map<?, ?> fields) || !fields.keySet().equals(Set.of("questionId", "version", "title"))
                    || !(fields.get("title") instanceof String title) || title.isBlank()
                    || title.codePointCount(0, title.length()) > MAX_QUESTION_TITLE_LENGTH) {
                throw new IllegalStateException("Invalid related question");
            }
            related.add(new RelatedQuestion(positiveInteger(fields.get("questionId")),
                    positiveInteger(fields.get("version")), title));
        }
        return related;
    }

    private static long positiveInteger(Object value) {
        if ((value instanceof Integer || value instanceof Long) && ((Number) value).longValue() > 0) {
            return ((Number) value).longValue();
        }
        throw new IllegalStateException("Invalid related question id or version");
    }
}
