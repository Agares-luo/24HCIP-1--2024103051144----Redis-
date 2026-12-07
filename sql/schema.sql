-- 项目一：用 Redis 开发聊天室网站
-- MySQL 8.0 冷区：账号、消息历史、审计日志
-- 执行方式：mysql -u root -p < sql/schema.sql

CREATE DATABASE IF NOT EXISTS chatroom
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE chatroom;

-- 账号表：昵称唯一性的最终裁决
CREATE TABLE IF NOT EXISTS account (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nickname VARCHAR(32) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status TINYINT NOT NULL DEFAULT 1 COMMENT '1=正常',
  PRIMARY KEY (id),
  UNIQUE KEY uk_account_nickname (nickname)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 消息表：msg_key 幂等键 + 时间索引 + 昵称序号复合索引
CREATE TABLE IF NOT EXISTS message (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  msg_key VARCHAR(128) NOT NULL COMMENT '昵称:序号，与 Redis 消息体共用',
  nickname VARCHAR(32) NOT NULL,
  content VARCHAR(500) NOT NULL,
  seq BIGINT UNSIGNED NOT NULL COMMENT '同一昵称内递增序号',
  sent_at BIGINT NOT NULL COMMENT '发送时间，epoch 毫秒',
  archived_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '归档时间',
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_msg_key (msg_key),
  KEY idx_message_sent_at (sent_at),
  KEY idx_message_nickname_seq (nickname, seq)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 审计表：登录 / 登出记录
CREATE TABLE IF NOT EXISTS audit_log (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nickname VARCHAR(32) NOT NULL,
  action VARCHAR(16) NOT NULL COMMENT 'login / logout',
  ip VARCHAR(45) DEFAULT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_audit_nickname_time (nickname, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
