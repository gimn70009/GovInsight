package com.publicmonitor.backend.domain.document.service;

import java.util.*;
import java.util.regex.Pattern;

/** Compact original structure for the model, independent of paid condition source identities. */
final class ParticipationProgramOutline {
    private static final Pattern SECTION = Pattern.compile(
            "^(?:[□■①-⑳❶-❿]|(?:\\d+(?:[.-]\\d+)*|[Ⅰ-Ⅻ]+|[가-하])[.)\\s]|[◦○ㅇ•-]\\s*\\().*");
    private static final Pattern TYPE = Pattern.compile("사업|과제|유형|구분|트랙|분야|부문|분류|코스|프로그램");

    private static final Pattern CONTACT = Pattern.compile(
            "연락처|전화번호|문의처|확인처|이메일|\\b\\d{2,4}[-)]\\d{3,4}-\\d{4}\\b|@");

    private ParticipationProgramOutline() {}

    static List<String> extract(String document) {
        var lines = new ArrayList<String>();
        boolean table = false;
        boolean header = false;
        boolean skipTable = false;
        boolean typeSection = false;
        for (var it = document.lines().iterator(); it.hasNext() && lines.size() < 96;) {
            String rawLine = it.next();
            String line = rawLine.strip();
            if (line.isBlank()) continue;
            if (line.equals("[표]")) { header = true; continue; }
            if (line.equals("[/표]")) { table = false; header = false; skipTable = false; continue; }
            if (skipTable) continue;
            if (CONTACT.matcher(line).find()) {
                skipTable = header;
                header = false;
                continue;
            }
            if (header || rawLine.contains("\t")) {
                if (header) {
                    table = typeSection || TYPE.matcher(line).find();
                    skipTable = !table;
                }
                header = false;
                if (!table && !typeSection && !TYPE.matcher(line).find()) continue;
                // Keep column positions. Omit long prose cells rather than truncating their names.
                String row = Arrays.stream(rawLine.split("\t", -1)).map(String::strip)
                        .map(cell -> cell.length() <= 64 ? cell : "").collect(java.util.stream.Collectors.joining("\t"));
                if (!row.isBlank() && row.length() <= 180) lines.add(row);
            } else if (SECTION.matcher(line).matches()) {
                typeSection = TYPE.matcher(line).find();
                if (line.length() <= 100) lines.add(line);
            } else if (line.length() <= 80 && (typeSection || TYPE.matcher(line).find())) {
                lines.add(line);
            }
        }
        return List.copyOf(lines);
    }
}
