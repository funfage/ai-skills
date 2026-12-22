package com.bank.mbank.util;

/** 流水查询的排序字段：只允许白名单内的列，避免前端传入任意 SQL 片段 */
public enum SortField {

    CREATE_TIME("create_time desc"),
    AMOUNT("amount desc");

    private final String column;

    SortField(String column) {
        this.column = column;
    }

    public String getColumn() {
        return column;
    }

    public static SortField of(String key) {
        if (key != null) {
            for (SortField field : values()) {
                if (field.name().equalsIgnoreCase(key)) {
                    return field;
                }
            }
        }
        return CREATE_TIME;
    }
}
