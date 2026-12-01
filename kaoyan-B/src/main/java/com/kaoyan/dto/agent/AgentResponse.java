package com.kaoyan.dto.agent;

import lombok.Data;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * FastAPI /internal/rag/chat 统一响应。
 */
@Data
public class AgentResponse {
    private String taskId;
    /** SUCCESS / FAILED */
    private String status;
    private Object result;
    private List<Object> references;
    private String releaseId;
    private String errorMessage;

    /** Accept an Agent result while discarding its Java-owned page links. */
    public void setResult(Object result) {
        if (result instanceof Map<?, ?> fields && fields.containsKey("resourceLinks")) {
            var copy = new LinkedHashMap<>(fields);
            copy.remove("resourceLinks");
            this.result = copy;
        } else {
            this.result = result;
        }
    }
}
