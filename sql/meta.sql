SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS edu_meta DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;

USE edu_meta;

CREATE TABLE IF NOT EXISTS table_info
(
    id          VARCHAR(64) PRIMARY KEY COMMENT '表编号',
    name        VARCHAR(128) COMMENT '表名称',
    role        VARCHAR(32) COMMENT '表类型(fact/dim)',
    description TEXT COMMENT '表描述'
) ENGINE=InnoDB;



CREATE TABLE IF NOT EXISTS column_info
(
    id          VARCHAR(64) PRIMARY KEY COMMENT '列编号',
    name        VARCHAR(128) COMMENT '列名称',
    type        VARCHAR(64) COMMENT '数据类型',
    role        VARCHAR(32) COMMENT '列类型(primary_key,foreign_key,measure,dimension)',
    examples    JSON COMMENT '数据示例',
    description TEXT COMMENT '列描述',
    alias       JSON COMMENT '列别名',
    table_id    VARCHAR(64) COMMENT '所属表编号'
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS metric_info
(
    id               VARCHAR(64) PRIMARY KEY COMMENT '指标编码',
    name             VARCHAR(128) COMMENT '指标名称',
    description      TEXT COMMENT '指标描述',
    relevant_columns JSON COMMENT '关联的列',
    alias            JSON COMMENT '指标别名'
) ENGINE=InnoDB;


CREATE TABLE IF NOT EXISTS column_metric
(
    column_id VARCHAR(64) COMMENT '列编号',
    metric_id VARCHAR(64) COMMENT '指标编号',
    PRIMARY KEY (column_id, metric_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS knowledge_build
(
    id                SMALLINT PRIMARY KEY,
    es_index          VARCHAR(255) NOT NULL,
    column_collection VARCHAR(255) NOT NULL,
    metric_collection VARCHAR(255) NOT NULL
) ENGINE=InnoDB;
