-- 吕庆客服渠道来源持久化增量 DDL。
-- 依赖：sql/base_sql 已创建 education_service。
-- 本文件只创建 lvqing 自有表，不修改 Owner 为 wenhao 的 chat_session。

USE `education_service`;
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `lvqing_chat_session_channel` (
    `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `session_id` VARCHAR(64) NOT NULL COMMENT '客服会话标识（逻辑关联 chat_session.session_id）',
    `source_channel` VARCHAR(32) NOT NULL COMMENT '会话首次来源渠道',
    `last_channel` VARCHAR(32) NOT NULL COMMENT '最近一次消息来源渠道',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次记录时间',
    `update_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最近更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_lvqing_chat_session_channel_session_id` (`session_id`),
    KEY `idx_lvqing_chat_session_channel_source_channel` (`source_channel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='吕庆客服会话渠道来源记录';

CREATE TABLE IF NOT EXISTS `lvqing_chat_pending_intent` (
    `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `session_id` VARCHAR(64) NOT NULL COMMENT '客服会话标识（逻辑关联 chat_session.session_id）',
    `intent_code` VARCHAR(64) NOT NULL COMMENT '待处理意图编码',
    `intent_label` VARCHAR(128) NOT NULL COMMENT '待处理意图显示名称',
    `query_text` TEXT NOT NULL COMMENT '脱敏后的待处理原始子句',
    `create_time` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '入队时间',
    PRIMARY KEY (`id`),
    KEY `idx_lvqing_pending_intent_session_id` (`session_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='吕庆客服多意图待续接队列';
