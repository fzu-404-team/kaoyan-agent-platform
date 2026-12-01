package com.kaoyan.export;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.kaoyan.common.ApiException;
import com.kaoyan.entity.Task;
import com.kaoyan.learning.LearningProfileEngine;
import com.kaoyan.learning.LearningProfiles;
import com.kaoyan.service.AdmissionLinksValidator;
import com.kaoyan.service.PersonalDocumentService;
import com.kaoyan.service.SchoolScoreStatistics;
import com.kaoyan.service.StudyStatService;
import com.kaoyan.service.TaskService;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Component;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.StreamSupport;
import static com.kaoyan.export.ExportContracts.*;

/** Builds reports exclusively from owner-authorized services, never client content or current question answers. */
@Component
public class ExportSources {
    private static final Pattern ANSWER_LINK = Pattern.compile("\\[([^\\]\\n]+)\\]\\((https?://[^\\s)]+)\\)");
    private final PersonalDocumentService notes;
    private final StudyStatService stats;
    private final ObjectProvider<LearningProfiles> profiles;
    private final TaskService tasks;
    private final ObjectMapper json;
    private final ExportCharts charts;

    public ExportSources(PersonalDocumentService notes, StudyStatService stats, ObjectProvider<LearningProfiles> profiles,
                         TaskService tasks, ObjectMapper json, ExportCharts charts) {
        this.notes = notes; this.stats = stats; this.profiles = profiles;
        this.tasks = tasks; this.json = json; this.charts = charts;
    }

    public void assertAvailable(long owner, Source source) {
        if (source.source().equals("NOTE")) notes.version(owner, source.documentId(), source.version());
        if (source.source().equals("TASK_RESULT")) task(owner, source.taskId());
    }

    public Content build(long owner, Source source) {
        return switch (source.source()) {
            case "NOTE" -> {
                var note = notes.version(owner, source.documentId(), source.version());
                if (!(note.get("title") instanceof String title) || !(note.get("content") instanceof String body))
                    throw new ApiException(409, "该笔记版本格式不完整，暂不可导出");
                yield new Content(title, "笔记 v" + source.version(), body, List.of());
            }
            case "LEARNING_REPORT" -> learning(owner);
            case "TASK_RESULT" -> result(owner, source);
            default -> throw new ApiException(400, "导出来源无效");
        };
    }

    private Task task(long owner, String id) {
        Task task = tasks.detail(owner, id);
        if (!"SUCCESS".equals(task.getStatus()) || task.getResultPayload() == null)
            throw new ApiException(409, "仅支持导出已成功完成的回答");
        JsonNode result = json.valueToTree(task.getResultPayload());
        if (!result.path("answer").isTextual() || !result.path("outcome").isTextual()
                || !result.path("explanationMode").isTextual())
            throw new ApiException(409, "该历史结果格式暂不支持导出");
        return task;
    }

    private Content result(long owner, Source source) {
        Task task = task(owner, source.taskId());
        JsonNode data = json.valueToTree(task.getResultPayload());
        boolean legacySummary = data.path("answer").asText().stripLeading().startsWith("以下为来源摘要");
        StringBuilder out = new StringBuilder();
        String title;
        switch (source.part()) {
            case "NOTE_PROPOSAL" -> {
                JsonNode proposal = data.path("documentProposal");
                if (!proposal.path("content").isTextual()) throw new ApiException(409, "该回答没有笔记建议");
                title = proposal.path("title").asText("笔记建议");
                out.append("> ").append(proposalStatus(owner, task.getId())).append("\n\n").append(proposal.path("content").asText());
            }
            case "STUDY_PLAN" -> {
                if (!data.path("studyPlan").isObject()) throw new ApiException(409, "该回答没有复习计划");
                title = "复习计划";
                plan(out, data.path("studyPlan"));
            }
            default -> {
                title = "考研助手回答";
                boolean legacyAdmission = data.path("admissionCheck").isObject();
                Map<String, Object> links = legacyAdmission
                        ? AdmissionLinksValidator.legacyLinks(data.path("admissionCheck"))
                        : AdmissionLinksValidator.registeredLinks(data.path("admissionLinks").path("schoolCode").asText(""));
                // Legacy admission prose may contain old conclusions; never export it.
                if (legacyAdmission) {
                    out.append(links == null
                            ? "该院校未在登记清单中，没有可展示的招生官网链接。请以院校官方渠道自行确认。"
                            : "已展示登记招生官网链接；请自行确认招生年份、专业及报考条件。").append("\n\n");
                } else {
                    out.append(legacySummary ? "此历史回答的资料不足，请重新提问以获取新的解答。" : answerWithoutSources(data))
                            .append("\n\n");
                    if (data.path("schoolCatalog").path("school").isObject()) catalog(out, data.path("schoolCatalog"));
                }
                if (data.path("studyPlan").isObject()) plan(out, data.path("studyPlan"));
                if (data.path("documentProposal").path("content").isTextual()) {
                    out.append("\n## 笔记建议\n\n").append(proposalStatus(owner, task.getId())).append("\n\n")
                            .append(data.path("documentProposal").path("content").asText()).append("\n\n");
                }
                recommendations(out, data);
                append(out, data.path("scoreFilter").path("notice"));
                if (links != null) linksBlock(out, links);
                if (!legacyAdmission) {
                    if (!legacySummary) append(out, data.path("notice"));
                    for (JsonNode item : data.path("followUp"))
                        if (!data.path("answer").asText().contains(item.asText()))
                            out.append("- ").append(cell(item)).append("\n");
                }
                strings(out, data.path("weakPoints"), "本次薄弱点：");
                if (data.hasNonNull("accuracy")) out.append("有效作答正确率：").append(cell(data.get("accuracy"))).append("%（不代表考试能力）\n\n");
                if (data.hasNonNull("standardAnswer")) out.append("历史作答：题目版本 ").append(cell(data.path("questionVersion")))
                        .append("；你的选择 ").append(cell(data.path("userAnswer"))).append("；标准答案 ").append(cell(data.path("standardAnswer"))).append("。\n\n");
            }
        }
        return new Content(title, "任务 " + task.getId(), out.toString(), List.of());
    }

    private static String answerWithoutSources(JsonNode data) {
        String answer = data.path("answer").asText()
                .replaceFirst("(?m)^\\s*(?:#{1,6} +|\\*\\*)?(?:查看依据|回答状态与依据|学习依据|参考来源|参考资料|参考文献)(?:[（(]\\d+[）)])?[：:]?(?:\\*\\*)? *$(?s:.*)", "")
                .replaceAll("(?m)^相关审核资料\\d+条.*查看依据.*$", "")
                .replaceAll("\\[(?:[Ss]\\d+|[\\w.-]+#\\d+)\\]", "");
        answer = ANSWER_LINK.matcher(answer).replaceAll(link -> Matcher.quoteReplacement(
                AdmissionLinksValidator.isRegisteredUrl(link.group(2)) ? link.group() : link.group(1)));
        for (JsonNode action : data.path("actions")) {
            if ("PRACTICE_CREATE".equals(action.path("type").asText())) {
                answer = answer.replace("点击“开始练习”，即可进入刷题页面作答。", "");
                break;
            }
        }
        if (!data.path("unverifiedCandidates").isEmpty())
            answer = answer.replaceAll("(?m)^院校目录中有[^\\n]*(?:\\n- [^\\n]*)*", "");
        if (!data.path("candidates").isEmpty()) {
            int year = examYear(data);
            boolean current = StreamSupport.stream(data.path("candidates").spliterator(), false)
                    .anyMatch(candidate -> !isHistorical(candidate, year));
            answer = answer.replaceAll("(?m)^以下为满足条件的候选清单.*$",
                    current ? "报考年目录候选见下方。" : "本次展示的候选中暂无报考年目录记录。");
        }
        return answer.strip();
    }

    private static int examYear(JsonNode data) {
        return data.path("profileSnapshot").path("examYear").asInt(data.path("conditions").path("examYear").asInt());
    }

    private static boolean isHistorical(JsonNode candidate, int year) {
        return "SCORE_HISTORY".equals(candidate.path("evidenceLevel").asText())
                || (year != 0 && candidate.path("year").asInt() != year);
    }

    private static void recommendations(StringBuilder out, JsonNode data) {
        List<JsonNode> candidates = new ArrayList<>();
        data.path("candidates").forEach(candidates::add);
        int year = examYear(data);
        if (!candidates.isEmpty() && candidates.stream().allMatch(c -> c.path("scoreMatch").isObject())) {
            for (String tier : List.of("REACH", "MATCH", "SAFE")) {
                var rows = candidates.stream().filter(c -> tier.equals(c.path("scoreMatch").path("tier").asText())).toList();
                if (rows.isEmpty()) continue;
                String group = switch (tier) {
                    case "REACH" -> "冲";
                    case "MATCH" -> "稳";
                    default -> "保";
                };
                out.append("\n## ").append(group).append(" · 历史分数分层\n\n");
                recommendationGroup(out, "", rows.stream().filter(c -> !isHistorical(c, year)).toList());
                recommendationGroup(out, "### 往年分数参考", rows.stream().filter(c -> isHistorical(c, year)).toList());
            }
        } else {
            recommendationGroup(out, "## 报考年候选", candidates.stream().filter(c -> !isHistorical(c, year)).toList());
            recommendationGroup(out, "## 往年分数参考", candidates.stream().filter(c -> isHistorical(c, year)).toList());
        }
        List<JsonNode> clues = new ArrayList<>();
        data.path("unverifiedCandidates").forEach(clues::add);
        recommendationGroup(out, "## 其他目录线索", clues);
    }

    private static void recommendationGroup(StringBuilder out, String title, List<JsonNode> rows) {
        if (rows.isEmpty()) return;
        if (!title.isEmpty()) out.append("\n").append(title).append("\n\n");
        for (JsonNode candidate : rows) {
            out.append("- ").append(cell(candidate.path("school"))).append(" · ").append(cell(candidate.path("major")))
                    .append(" · ").append(cell(candidate.path("college"))).append(" · ")
                    .append(cell(candidate.path("year"))).append(" 年");
            if (candidate.hasNonNull("track")) out.append(" · ").append(cell(candidate.path("track")));
            if ("special".equals(candidate.path("admissionCategory").asText())) out.append(" · 专项资格待核对");
            var level = candidate.path("evidenceLevel").asText(candidate.path("catalogReview").asText());
            if ("USER_APPROVED".equals(level) || "CATALOG_CHECKED".equals(level)) out.append(" · 报考条件及目录待官网核对");
            if ("SCORE_HISTORY".equals(level)) out.append(" · 仅有往年录取统计，报考年招生待核对");
            out.append("\n");
            String subjects = join(candidate.path("examSubjects"));
            if (!subjects.isBlank()) out.append("  考试科目 ").append(subjects).append("\n");
            var match = candidate.path("scoreMatch");
            if (match.isObject()) out.append("  ").append(cell(match.path("statYear"))).append(" 年最低 ")
                    .append(cell(match.path("minScore"))).append("／中位 ").append(cell(match.path("medianScore"))).append("\n");
            var support = candidate.path("citationSupport").path("status").asText();
            var explanation = candidate.path("explanation");
            if (("SUPPORTED".equals(support) || "PARTIAL".equals(support)) && explanation.isTextual())
                out.append("  ").append(cell(explanation)).append("\n");
        }
        out.append("\n");
    }

    private String proposalStatus(long owner, String taskId) {
        Integer applied = notes.appliedVersion(owner, taskId);
        return applied == null ? "待确认建议：本次建议尚未保存为个人笔记，导出不会自动保存。"
                : "本次建议已确认保存为笔记 v" + applied + "；此处导出原始建议，后续修改以笔记页的正式版本为准。";
    }

    @SuppressWarnings("unchecked")
    private void linksBlock(StringBuilder out, Map<String, Object> links) {
        out.append("\n## 招生官网链接\n\n");
        out.append("登记院校：").append(cell(links.get("schoolName"))).append("\n\n");
        out.append("登记年份：").append(cell(links.get("registeredYear")))
                .append("（登记年份不代表网址当前内容年份或最新招生年度）\n\n");
        for (Object entry : (List<Object>) links.get("entryUrls"))
            out.append("- [").append(cell(entry)).append("](").append(entry).append(")\n");
        out.append("\n请自行确认招生年份、专业及报考条件。\n\n");
    }

    private Content learning(long owner) {
        JsonNode statistics = json.valueToTree(stats.learning(owner, null, null, null));
        StringBuilder out = new StringBuilder("## 近30天学习统计\n\n");
        out.append("统计区间：").append(statistics.path("from").asText()).append(" 至 ").append(statistics.path("to").asText())
                .append("（上海日期，含今天）。统计按有效已提交作答次数计算，画像按去重独立证据计算，二者分母不同。\n\n");
        out.append("| 指标 | 数值 |\n| --- | --- |\n");
        row(out, "有效作答次数", cell(statistics.path("questionCount")));
        row(out, "正确次数", cell(statistics.path("correctCount")));
        row(out, "正确率", percent(statistics.path("accuracy")));
        row(out, "去重题数", cell(statistics.path("uniqueQuestions")));
        row(out, "当前错题标记（不按作答日期筛选）", cell(statistics.path("wrongCount")));
        row(out, "学习时长", "未记录");
        out.append("\n### 每日有效作答\n\n| 上海日期 | 作答 | 正确 |\n| --- | --- | --- |\n");
        for (JsonNode day : statistics.path("daily")) row(out, cell(day.path("statDate")), cell(day.path("questionCount")), cell(day.path("correctCount")));
        if (statistics.path("questionCount").asInt() == 0) out.append("\n暂无有效作答，正确率及薄弱点暂无法判断。\n");
        out.append("\n### 知识点统计\n\n| 知识点 | 作答 | 正确 | 样本提示 |\n| --- | --- | --- | --- |\n");
        for (JsonNode point : statistics.path("knowledgePoints")) row(out, cell(point.path("knowledgePoint")), cell(point.path("questionCount")),
                cell(point.path("correctCount")), point.path("sampleInsufficient").asBoolean() ? "样本不足" : "仅反映区间作答");
        LearningProfiles profileService = profiles.getIfAvailable();
        JsonNode profile = profileService == null ? json.nullNode() : json.valueToTree(profileService.profile(owner));
        String version = "规则报告 " + statistics.path("from").asText() + "—" + statistics.path("to").asText();
        out.append("\n## 学情画像与复习建议\n\n");
        if (profile.isNull()) out.append("学情画像功能尚未启用；以上仅为有效作答统计。\n\n");
        else {
            version += " · 画像 v" + profile.path("revision").asInt();
            out.append("画像更新时间：").append(cell(profile.path("updatedAt"))).append("；算法 ").append(cell(profile.path("algorithmVersion")))
                    .append("；蓝图 ").append(cell(profile.path("blueprintVersion"))).append("。画像是独立快照，不限于上面的30天区间。\n\n");
            out.append("| 画像指标 | 数值 |\n| --- | --- |\n");
            row(out, "独立样本", cell(profile.path("independentSamples")));
            row(out, "辅助样本", cell(profile.path("assistedSamples")));
            row(out, "未知样本", cell(profile.path("unknownSamples")));
            row(out, "蓝图覆盖", percent(profile.path("coverage")));
            row(out, "408实验性参考分（未经整卷校准）", profile.path("referenceScore").isNumber() ? cell(profile.get("referenceScore")) : "证据不足");
            strings(out, profile.path("notices"), "提示：");
            out.append("\n掌握指数反映现有证据；辅助与未知作答不视为独立掌握。无样本不等于不会，参考分不能用于预测录取概率。\n\n");
            out.append("| 科目／知识点／难度 | 独立 | 正确 | 辅助 | 未知 | 掌握指数 | 复习建议 |\n| --- | --- | --- | --- | --- | --- | --- |\n");
            for (JsonNode group : profile.path("groups")) row(out,
                    cell(group.path("subject")) + "／" + cell(group.path("knowledgePoint")) + "／" + cell(group.path("difficulty")),
                    cell(group.path("samples")), cell(group.path("correct")), cell(group.path("assisted")), cell(group.path("unknown")),
                    percent(group.path("masteryIndex")), advice(group));
            if (profile.path("groups").isEmpty()) out.append("\n尚未建立知识点画像，可先完成一次诊断或练习。\n");
        }
        return new Content("学习情况分析报告", version, out.toString(), charts.learning(statistics, profile));
    }

    private static String advice(JsonNode group) {
        if (group.path("samples").asInt() < LearningProfileEngine.MIN_SAMPLES || !group.path("masteryIndex").isNumber()) return "样本不足，先补充独立练习";
        if (group.path("anomaly").asBoolean()) return "证据异常，先核对作答记录";
        return group.path("masteryIndex").asDouble() < 0.6 ? "优先复习概念并独立练习" : "间隔复习并继续验证";
    }
    private static void plan(StringBuilder out, JsonNode plan) {
        out.append("\n## 复习安排\n\n建议可调整，未自动创建练习或保存笔记。\n\n");
        for (JsonNode day : plan.path("days")) {
            out.append("\n### 第 ").append(day.path("day").asInt()).append(" 天 · ").append(cell(day.path("topic"))).append("\n\n");
            strings(out, day.path("tasks"), "");
        }
    }
    private static void catalog(StringBuilder out, JsonNode catalog) {
        out.append("\n## ").append(cell(catalog.path("school").path("name"))).append(" · 库内信息\n\n")
                .append(cell(catalog.path("school").path("province"))).append(" · ")
                .append(cell(catalog.path("school").path("level"))).append("\n\n")
                .append("查询年份：").append(cell(catalog.path("targetYear")))
                .append("；已有年份：").append(join(catalog.path("availableYears")))
                .append("；匹配专业 ").append(cell(catalog.path("total"))).append(" 条。\n\n")
                .append("采集待核实资料不代表已完成官方核验。\n\n");
        if (catalog.path("details").isEmpty()) out.append("库内暂无符合本次条件的专业记录，未使用其他年份替代。\n\n");
        for (JsonNode warning : catalog.path("warnings")) out.append("提示：").append(cell(warning.path("message"))).append("\n\n");
        for (JsonNode row : catalog.path("details")) {
            out.append("### ").append(cell(row.path("year"))).append("年 · ").append(cell(row.path("majorName")))
                    .append("（").append(cell(row.path("majorCode"))).append("）\n\n");
            JsonNode context = row.path("admissionMetrics");
            if (context.isObject()) out.append(cell(context.path("college"))).append(" · ")
                    .append(cell(context.path("track"))).append("\n\n");
            catalogMetric(out, context.path("enrollment"), "招生计划", row.path("enrollmentCount"), row.path("year"));
            catalogMetric(out, context.path("cutoffReference"), "复试参考线", row.path("scoreLine"), row.path("year"));
            if (row.hasNonNull("remark")) out.append("原登记备注：").append(cell(row.path("remark"))).append("\n\n");
        }
        JsonNode scores = catalog.path("scoreStatistics");
        if (scores.isObject()) {
            out.append("### 往年录取分数统计（共 ").append(cell(scores.path("total"))).append(" 条）\n\n")
                    .append(cell(scores.path("notice"))).append("\n\n");
            for (JsonNode row : scores.path("items")) {
                out.append("- ").append(cell(row.path("year"))).append("年 · ").append(cell(row.path("college")))
                        .append(" · ").append(cell(row.path("majorName"))).append("（").append(cell(row.path("majorCode")))
                        .append("） · 科目").append(cell(row.path("examCombo")))
                        .append("：复试线 ").append(cell(row.path("retestLine")))
                        .append("，最低 ").append(cell(row.path("minScore")))
                        .append("，中位 ").append(cell(row.path("medianScore")))
                        .append("，平均 ").append(cell(row.path("avgScore")))
                        .append("，最高 ").append(cell(row.path("maxScore")))
                        .append("，公布录取 ").append(cell(row.path("admittedCount"))).append(" 人");
                if (!row.path("flags").isEmpty()) out.append("；数据提示：").append(scoreFlags(row.path("flags")));
                out.append("\n");
            }
            out.append("\n");
        }
    }

    private static void catalogMetric(StringBuilder out, JsonNode metric, String label, JsonNode legacy, JsonNode year) {
        if (!metric.isObject()) {
            out.append(label).append("：").append(legacy.isNumber() ? cell(year) + "年原登记 " + cell(legacy) : "未收录或未通过校验")
                    .append("\n\n");
            return;
        }
        String status = metric.path("status").asText();
        String state = switch (status) {
            case "OFFICIAL" -> "官方来源"; case "UNVERIFIED" -> "第三方·待核实";
            case "NOT_PUBLISHED" -> "未公布"; case "SCOPE_MISMATCH" -> "范围不匹配";
            case "CONFLICT" -> "来源冲突"; default -> "未找到可靠来源";
        };
        out.append(cell(metric.path("year"))).append("年 ").append(label).append("：")
                .append(metric.path("value").isNumber() ? cell(metric.path("value")) + (label.equals("招生计划") ? "人" : "分") : state)
                .append(" · ").append(state).append("\n\n");
        String basis = switch (metric.path("basis").asText()) {
            case "ORDINARY_EXAM" -> "统考计划";
            case "TOTAL_INCLUDING_RECOMMENDED" -> "招生总计划（含推免）";
            case "TOTAL_UNSPECIFIED" -> "招生总计划（是否含推免未说明）";
            default -> "";
        };
        out.append(basis).append(" · ").append(cell(metric.path("scopeLabel"))).append("\n\n");
        if (metric.hasNonNull("notice")) out.append(cell(metric.path("notice"))).append("\n\n");
        for (JsonNode source : metric.path("sources")) {
            out.append("- 来源：").append(cell(source.path("title"))).append(" · ").append(cell(source.path("url")))
                    .append(" · ").append(cell(source.path("locator"))).append(" · 获取于 ")
                    .append(cell(source.path("retrievedAt"))).append("\n");
        }
        out.append("\n");
    }

    private static void append(StringBuilder out, JsonNode value) {
        if (value.isValueNode() && !value.isNull() && !value.asText().isBlank()) out.append(value.asText()).append("\n\n");
    }
    private static void strings(StringBuilder out, JsonNode values, String prefix) {
        for (JsonNode value : values) if (value.isTextual()) out.append("- ").append(prefix).append(cell(value)).append("\n");
        out.append("\n");
    }
    private static String scoreFlags(JsonNode values) {
        var parts = new ArrayList<String>();
        for (JsonNode value : values) if (value.isTextual()) parts.add(escape(SchoolScoreStatistics.FLAG_LABELS.getOrDefault(value.asText(), "数据待核对")));
        return String.join("、", parts);
    }

    private static String join(JsonNode values) {
        var parts = new ArrayList<String>();
        for (JsonNode value : values) if (value.isValueNode()) parts.add(cell(value));
        return String.join("、", parts);
    }
    private static String percent(JsonNode value) { return value.isNumber() ? String.format(java.util.Locale.ROOT, "%.1f%%", value.asDouble() * 100) : "证据不足"; }
    private static String cell(JsonNode value) { return value.isMissingNode() || value.isNull() ? "未记录" : escape(value.asText()); }
    private static String cell(Object value) { return value == null ? "未记录" : escape(String.valueOf(value)); }
    private static String escape(String text) { return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ").replace("<", "＜").replace(">", "＞"); }
    private static void row(StringBuilder out, String... cells) { out.append("| ").append(String.join(" | ", cells)).append(" |\n"); }
}
