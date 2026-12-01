package com.kaoyan.learning;

import com.kaoyan.common.ApiException;
import com.kaoyan.common.Result;
import com.kaoyan.security.UserContext;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
public class EstimateController {
    public record Status(boolean enabled) {}

    private final ObjectProvider<LearningEstimate> estimates;
    private final ObjectProvider<SchoolScoreComparison> comparisons;

    @GetMapping("/api/learning/estimate/status")
    public Result<Status> status() {
        return Result.ok(new Status(estimates.getIfAvailable() != null));
    }

    @GetMapping("/api/learning/estimate")
    public Result<LearningEstimate.Result> estimate(@RequestParam(defaultValue = "50") int questionCount) {
        if (questionCount < 1 || questionCount > 200) throw new ApiException(400, "计划题量须在1到200之间");
        return Result.ok(enabled(estimates).estimate(UserContext.currentUserId(), questionCount));
    }

    @PostMapping("/api/schools/score-comparisons")
    public Result<SchoolScoreComparison.Result> compare(@Valid @RequestBody SchoolScoreComparison.Request request) {
        return Result.ok(enabled(comparisons).compare(UserContext.currentUserId(), request));
    }

    private static <T> T enabled(ObjectProvider<T> provider) {
        T service = provider.getIfAvailable();
        if (service == null) throw new ApiException(503, "实验性估分与分数对比尚未启用");
        return service;
    }
}
