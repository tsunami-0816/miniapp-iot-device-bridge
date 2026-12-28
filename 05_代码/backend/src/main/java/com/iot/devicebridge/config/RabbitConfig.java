package com.iot.devicebridge.config;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.rabbit.annotation.EnableRabbit;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * 指令超时重试队列（P2-3：以架构定稿 30s 为准）：
 * iot.cmd.retry（x-message-ttl=30000，DLX→iot.cmd.dlx）→ 死信路由到 iot.cmd.dlq 由消费者记为 failed。
 */
@Configuration
@EnableRabbit
public class RabbitConfig {

    @Value("${app.rabbit.cmd-retry:iot.cmd.retry}")
    private String cmdRetry;

    @Value("${app.rabbit.cmd-dlq:iot.cmd.dlq}")
    private String cmdDlq;

    @Value("${app.rabbit.retry-ttl-ms:30000}")
    private int retryTtlMs;

    @Bean
    public DirectExchange cmdDlxExchange() {
        return new DirectExchange("iot.cmd.dlx", true, false);
    }

    @Bean
    public Queue cmdRetryQueue() {
        return QueueBuilder.durable(cmdRetry)
                .withArgument("x-message-ttl", retryTtlMs)
                .withArgument("x-dead-letter-exchange", "iot.cmd.dlx")
                .withArgument("x-dead-letter-routing-key", cmdDlq)
                .build();
    }

    @Bean
    public Queue cmdDlqQueue() {
        return QueueBuilder.durable(cmdDlq).build();
    }

    @Bean
    public Binding cmdDlqBinding() {
        return BindingBuilder.bind(cmdDlqQueue()).to(cmdDlxExchange()).with(cmdDlq);
    }
}