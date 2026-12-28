package com.iot.devicebridge.common;

import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

/** 全局异常 → 统一响应体；任何未预期异常都兜底 5002，不向前端泄露堆栈。 */
@RestControllerAdvice
public class GlobalExceptionHandler {
    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(BizException.class)
    public ResponseEntity<Result<Void>> handleBiz(BizException e, HttpServletRequest req) {
        ErrorCode ec = e.getErrorCode();
        if (ec == ErrorCode.INTERNAL_ERROR) {
            log.error("biz internal error uri={} traceId={}", req.getRequestURI(), TraceContext.get(), e);
        } else {
            log.warn("biz error uri={} code={} msg={} traceId={}", req.getRequestURI(), ec.code(), e.getMessage(), TraceContext.get());
        }
        return ResponseEntity.status(ec.httpStatus()).body(Result.fail(ec, e.getMessage()));
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, MissingServletRequestParameterException.class,
            MethodArgumentTypeMismatchException.class, MissingRequestHeaderException.class,
            HttpMessageNotReadableException.class, IllegalArgumentException.class})
    public ResponseEntity<Result<Void>> handleBadRequest(Exception e) {
        log.warn("invalid param: {} traceId={}", e.getMessage(), TraceContext.get());
        return ResponseEntity.status(400).body(Result.fail(ErrorCode.INVALID_PARAM, ErrorCode.INVALID_PARAM.message()));
    }

    @ExceptionHandler(NoResourceFoundException.class)
    public ResponseEntity<Result<Void>> handleNotFound(NoResourceFoundException e) {
        return ResponseEntity.status(404).body(Result.fail(ErrorCode.NOT_FOUND, ErrorCode.NOT_FOUND.message()));
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    public ResponseEntity<Result<Void>> handleMethod(HttpRequestMethodNotSupportedException e) {
        return ResponseEntity.status(405).body(new Result<>(ErrorCode.INVALID_PARAM.code(), "不支持的请求方法", null,
                TraceContext.get(), System.currentTimeMillis()));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<Result<Void>> handleOther(Exception e, HttpServletRequest req) {
        log.error("unhandled error uri={} traceId={}", req.getRequestURI(), TraceContext.get(), e);
        return ResponseEntity.status(500).body(Result.fail(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.message()));
    }
}