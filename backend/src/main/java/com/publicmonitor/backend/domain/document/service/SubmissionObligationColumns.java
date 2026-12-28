package com.publicmonitor.backend.domain.document.service;

import java.util.List;

/** Distinguishes a merged obligation/recipient heading from subcolumns for separate roles. */
record SubmissionObligationColumns(int header, int first, int second, String leftRole, String rightRole) {
    record Obligation(String marker, String target) {}

    static SubmissionObligationColumns detect(String[] rows, List<String> labels, int number) {
        if (number < 0 || labels.stream().filter(s -> s.matches("(?:부속)?서류명|제출서류|제출자료")).count() != 1) return null;
        int first = -1, second = -1;
        for (int c = 0; c < labels.size(); c++) {
            if (!labels.get(c).matches("필수여부|제출여부|필수선택")) continue;
            if (first == -1) first = c;
            else if (second == -1) second = c;
            else return null;
        }
        if (first < 0) return null;
        var next = rows[1].split("\t", -1);
        int header = 0;
        String left = null, right = null;
        if (second >= 0 && !numeric(next[number])) {
            left = SubmissionMatrix.compact(next[first]);
            right = SubmissionMatrix.compact(next[second]);
            if (!left.matches("(?:주관|참여|공동|위탁)(?:기관|기업)?")
                    || !right.matches("(?:주관|참여|공동|위탁)(?:기관|기업)?") || left.equals(right)) return null;
            header = 1;
        }
        if (rows.length <= header + 1) return null;
        for (int i = header + 1; i < rows.length; i++) {
            String[] cells = rows[i].split("\t", -1);
            if (!numeric(cells[number])) return null;
            if (header == 0 && second >= 0 && !SubmissionMatrix.compact(cells[second]).matches(
                    "(?:[가-힣·/]+별|[가-힣·/]*(?:기관|기업|신청자))(?:\\d+(?:개|부|식))?")) return null;
        }
        return new SubmissionObligationColumns(header, first, second, left, right);
    }

    private static boolean numeric(String cell) {
        return cell.strip().matches("\\d+[.)]?");
    }

    boolean handles(int column) {
        return column == first || column == second;
    }

    Obligation read(String[] cells) {
        String level = marker(cells[first]);
        if (leftRole == null) {
            if (level == null || level.isEmpty()) return null;
            return new Obligation(level, second < 0 ? null : cells[second].strip());
        }
        String other = marker(cells[second]);
        if (level == null || other == null || level.isEmpty() && other.isEmpty()) return null;
        if (other.isEmpty()) return new Obligation(level, leftRole);
        if (level.isEmpty()) return new Obligation(other, rightRole);
        if (level.equals(other)) return new Obligation(level, leftRole + " · " + rightRole);
        return new Obligation("해당시", leftRole + " " + level + " / " + rightRole + " " + other);
    }

    private static String marker(String value) {
        return switch (SubmissionMatrix.compact(value)) {
            case "필수", "필수제출" -> "필수";
            case "해당시", "해당시필수", "해당시제출" -> "해당시";
            case "선택", "선택제출" -> "선택";
            case "-", "—" -> "";
            default -> null;
        };
    }
}
