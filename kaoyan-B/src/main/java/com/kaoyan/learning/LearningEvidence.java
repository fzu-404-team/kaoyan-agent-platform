package com.kaoyan.learning;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.kaoyan.entity.PracticeRecord;
import com.kaoyan.mapper.PracticeRecordMapper;
import com.kaoyan.service.ChatRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Repository;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Account-scoped evidence used by the learning profile and the estimator. */
@Repository
@RequiredArgsConstructor
public class LearningEvidence {
    private final ChatRepository db;
    private final PracticeRecordMapper records;

    List<LearningProfileEngine.Evidence> forProfile(long owner) {
        var attempts = records.selectList(new LambdaQueryWrapper<PracticeRecord>()
                .eq(PracticeRecord::getUserId, owner)
                .eq(PracticeRecord::getGradingStatus, "valid")
                .isNotNull(PracticeRecord::getIsCorrect));
        Map<Long, Integer> hints = new HashMap<>();
        for (var row : db.rows("""
                SELECT i.record_id,i.hint_level FROM practice_session_item i
                JOIN practice_record r ON r.id=i.record_id WHERE r.user_id=?
                """, owner)) {
            hints.put(((Number) row.get("recordId")).longValue(), ((Number) row.get("hintLevel")).intValue());
        }
        return attempts.stream().map(row -> new LearningProfileEngine.Evidence(row, hints.get(row.getId()))).toList();
    }
}
