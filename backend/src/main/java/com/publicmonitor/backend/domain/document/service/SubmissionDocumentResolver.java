package com.publicmonitor.backend.domain.document.service;

import com.publicmonitor.backend.domain.document.entity.AttachmentParseStatus;
import com.publicmonitor.backend.domain.document.entity.DocumentAttachment;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.Preparation;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.PreparationItem;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.RequirementSource;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionDocument;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionGuide;
import com.publicmonitor.backend.domain.document.web.dto.DocumentDetectionDetailResponse.SubmissionNote;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.regex.Pattern;

/** Supplements a proposal checklist with explicit submission sections from the same notice version. */
final class SubmissionDocumentResolver {
    static final int MAX_TEXT = 200_000;
    private static final int MAX_BLOCK = 8_000;
    private static final String DOCUMENT = "체크리스트|계획서|신청서|공적조서|동의서|확인서|증명서|증명원|확약서|서약서|추천서|제안서|보고서|재무제표|등록증|등기부등본|등본|초본|증빙양식|증빙서류|증빙자료|이력서|사본|공문|발표자료|요약서|지정증|지정서|대조표|각서|신고서|고유번호증|운영규정|사업실적|협정서";
    private static final Pattern TITLE = Pattern.compile("^.{0,150}?(?:" + DOCUMENT + ")[\\\"”’']?(?:\\h*(?:각\\h*)?\\d+\\h*(?:부|매|개|식))?(?:\\h*[（(][^\\n]{0,100}[)）])?(?:\\h*(?:각\\h*)?\\d+\\h*(?:부|매|개|식))?\\h*$");
    private static final Pattern HEADING = Pattern.compile("^(?:(?:[□■*]|" + SubmissionListSyntax.BULLET + "|\\d+[.)]|[가-하][.)])\\h*)?[<\\[(（]?\\h*((?:(?:협약|선정|평가)[가-힣\\h]{0,12})?(?:제\\h*출|신\\h*청|접\\h*수|구\\h*비)\\h*(?:서\\h*류|자\\h*료)(?:\\h*(?:목록|안내))?)\\h*[>\\])）]?\\h*[:：]?\\h*(.*)$");
    private static final Pattern PREFIX = Pattern.compile("^(?:[①-⑳□○◦●ㅇ•-]|\\d+[.)])\\h*");
    private static final Pattern REFERENCE = Pattern.compile("^[\\[(（](?:붙임|별첨|첨부|서식|별지|양식)\\h*(?:제\\h*)?[\\d, .-]+(?:호)?[\\])）]\\h*");
    private static final Pattern COLUMN = Pattern.compile("(?:유형\\h*\\d+|주관(?:연구개발)?기관|공동(?:연구개발)?기관|영리기관|비영리기관|개인기업|법인기업)");
    private static final Pattern MARK = Pattern.compile("[○◯O●◎✓√X×✕✗-]", Pattern.CASE_INSENSITIVE);
    private static final Pattern OUTLINE = Pattern.compile("^(?:[□■]|\\d+(?:[.)]\\h*|\\h+)|[가-하][.)]\\h*)");
    private static final Pattern BOUNDARY = Pattern.compile("^(?:[<\\[(（]?\\h*)?(?:평가\\h*및\\h*선정절차|신청[·ㆍ\\h]*접수$|문의처|유의사항|서류\\h*작성|(?:신청|제출|접수)\\h*(?:방법|방식|기간|기한|장소|일정)|평가\\h*(?:방법|기준)|선정\\h*절차|지원\\h*(?:내용|자격)|첨부\\h*파일|붙임\\h*\\d|서식\\h*\\d|별지\\h*\\d)");
    private static final Pattern BLOCKED = Pattern.compile("^(?:[□■\\[<(]|\\d+[.)])?\\h*(?:참고\\h*자료|작성\\h*예시|작성\\h*견본|양식\\h*목록|첨부\\h*목록)");
    private static final Pattern EXCLUDED_FILE = Pattern.compile("(?i)예시|견본|FAQ|참고자료|신청서|계획서|동의서|서식|양식|운영지침");
    private static final Pattern CONDITIONAL = Pattern.compile("해당\\h*(?:시|자|기업|기관)|경우|한하여|한해|한함|대상만|기관만|기업만|택\\h*1|택일|중\\h*하나");
    private static final Pattern EXEMPTION = Pattern.compile("제출\\h*(?:불필요|면제|생략)|제출하지|미제출|해당\\h*없음");

    private static final Pattern ROUND = Pattern.compile("^(?:[ㅇ○◦•-]\\h*)?[(（](사전심사|예선|본선|결선)\\h*제출물[)）]\\h*(.+)$");
    private static final Pattern TRACK = Pattern.compile("(?i)^(?:[가-하\\d]+[.)]\\h*)?((?:track|트랙)\\h*\\d+)\\b.*");
    private static final Pattern CAUTION = Pattern.compile("^(?:[※<\\[(（]\\h*)?(?:(?:제출|작성)(?:\\h*시)?\\h*)?(?:유의|주의)(?:\\h*사항|$)");
    private static final Pattern ACTOR = Pattern.compile("^([가-힣· ]{1,40}(?:[이가]\\h*있는|[을를]\\h*선정한)\\h*경우)\\h+(.+)$");

    private SubmissionDocumentResolver() {}

    static boolean eligibleFile(String name) {
        return name != null && (!EXCLUDED_FILE.matcher(name).find() || name.matches(".*(?:공고|모집|안내).*"));
    }

    record Resolution(SubmissionGuide guide, List<DocumentAttachment> attachments) {}

    static SubmissionGuide resolve(String body, List<DocumentAttachment> attachments, Preparation preparation) {
        return resolveWithSources(body, attachments, preparation).guide();
    }

    static Resolution resolveWithSources(String body, List<DocumentAttachment> attachments, Preparation preparation) {
        var selected = SubmissionAttachmentSelector.select(attachments, file -> {
            if (!eligibleFile(file.getFileName())) return false;
            var documents = new LinkedHashMap<String, SubmissionDocument>();
            collect(file.getExtractedText(), file.getFileName(), documents, new LinkedHashMap<>());
            return !documents.isEmpty();
        });
        return new Resolution(resolveSelected(body, selected, preparation, new AttachmentPageIndex(attachments)), selected);
    }

    private static SubmissionGuide resolveSelected(String body, List<DocumentAttachment> attachments, Preparation preparation,
                                                    AttachmentPageIndex pages) {
        var documents = new LinkedHashMap<String, SubmissionDocument>();
        var notes = new LinkedHashMap<String, SubmissionNote>();
        collect(body, null, documents, notes);
        for (var attachment : attachments) {
            String name = attachment.getFileName();
            if (attachment.getParseStatus() != AttachmentParseStatus.COMPLETED
                    || !eligibleFile(name)) continue;
            collect(attachment.getExtractedText(), name, documents, notes);
        }
        var structured = documents.values().stream()
                .filter(item -> "제출서류 표".equals(item.source().sectionTitle())).toList();
        var result = new ArrayList<>(documents.values().stream().filter(item ->
                "제출서류 표".equals(item.source().sectionTitle()) || !item.conditions().isEmpty()
                || item.appliesTo() != null || structured.stream().noneMatch(table ->
                    canonicalTitle(table.title()).equals(canonicalTitle(item.title()))
                    && java.util.Objects.equals(table.stage(), item.stage())
                    && java.util.Objects.equals(table.requirementLevel(), item.requirementLevel()))).toList());
        if (preparation != null && preparation.submissionDocuments() != null) {
            for (var item : preparation.submissionDocuments()) {
                if (!grounded(item, body, attachments)) continue;
                // Explicit current-source rows keep their type/period/recipient conditions over a generic saved title.
                var savedNames = NumberedSubmissionList.items(item.title());
                if (savedNames.isEmpty() ? result.stream().anyMatch(raw -> sameDocument(raw, item.title(), item.stage()))
                        : savedNames.stream().allMatch(name -> result.stream().anyMatch(raw -> sameDocument(raw, name, item.stage())))) continue;
                result.add(new SubmissionDocument(item.title(), item.detail(), item.requirementLevel(),
                        item.stage(), item.appliesTo(), item.source()));
            }
        }
        return new SubmissionGuide(result.stream().filter(item -> !coveredCategory(item, result))
                .map(item -> preferenceScope(item, body, attachments))
                .map(SubmissionDocumentDisplay::prepare)
                .map(pages::locate).toList(), List.copyOf(notes.values()));
    }

    private static SubmissionDocument preferenceScope(SubmissionDocument item, String body, List<DocumentAttachment> files) {
        var source = item.source();
        if (source == null || "OPTIONAL".equals(item.requirementLevel()) || "RECOMMENDED".equals(item.requirementLevel())) return item;
        String text = "NOTICE_BODY".equals(source.origin()) ? body : files.stream()
                .filter(file -> java.util.Objects.equals(file.getFileName(), source.attachmentName()))
                .map(DocumentAttachment::getExtractedText).filter(java.util.Objects::nonNull).findFirst().orElse("");
        if (!SubmissionPreferenceScope.contains(source.excerpt(), text)) return item;
        var conditions = new ArrayList<>(item.conditions());
        if (!conditions.contains(SubmissionPreferenceScope.CONDITION)) conditions.add(SubmissionPreferenceScope.CONDITION);
        return new SubmissionDocument(item.title(), item.detail(), "CONDITIONAL", item.stage(),
                SubmissionPreferenceScope.target(item.appliesTo()), source, item.documentNames(), conditions, item.formats());
    }

    private static boolean coveredCategory(SubmissionDocument candidate, List<SubmissionDocument> documents) {
        // A named table row is an actual deliverable; only reconcile generic list/saved references.
        if (!candidate.documentNames().isEmpty() || candidate.source() == null) return false;
        String category = cleanTitle(candidate.title()).replaceAll("\\h*(?:각\\h*)?\\d+\\h*(?:부|매)$", "").strip();
        if (!category.matches("(?:증빙|제출|구비)\\h*(?:서류|자료)")) return false;
        String categoryKey = category.replaceAll("\\s+", "");
        String quote = candidate.source().excerpt().replaceAll("\\s+", "");
        var members = documents.stream().filter(item -> item != candidate && item.source() != null
                && java.util.Objects.equals(candidate.source().origin(), item.source().origin())
                && java.util.Objects.equals(candidate.source().attachmentName(), item.source().attachmentName())
                && (candidate.stage() == null || item.stage() == null || candidate.stage().equals(item.stage()))
                && cleanTitle(item.title()).replaceAll("\\s+", "")
                    .matches("[（(\\[]" + Pattern.quote(categoryKey) + "[)）\\]].+")).toList();
        if (members.isEmpty()) return false;
        // All numbered references must resolve within the same submission stage.
        var references = Pattern.compile("([①-⑳][①-⑳·ㆍ,/]*)(?:[（(])?" + Pattern.quote(categoryKey)).matcher(quote);
        var numbers = new java.util.LinkedHashSet<String>();
        while (references.find()) {
            references.group(1).codePoints().filter(number -> number >= '①' && number <= '⑳')
                    .mapToObj(Character::toString).forEach(numbers::add);
        }
        if (!numbers.isEmpty()) return numbers.stream().allMatch(number -> members.stream().anyMatch(member -> {
            String name = cleanTitle(member.title()).replaceAll("\\s+", "");
            return member.source().excerpt().replaceAll("\\s+", "").contains(number + name);
        }));
        // A saved category quoting a concrete named row is not another document.
        return members.stream().anyMatch(member -> quote.contains(cleanTitle(member.title()).replaceAll("\\s+", "")));
    }

    private static boolean grounded(PreparationItem item, String body, List<DocumentAttachment> attachments) {
        boolean eligible = item != null && item.title() != null && !item.title().isBlank()
                && !"RECOMMENDED".equals(item.requirementLevel()) && item.source() != null
                && ("NOTICE_BODY".equals(item.source().origin()) || "ATTACHMENT".equals(item.source().origin()))
                && item.source().excerpt() != null && !item.source().excerpt().isBlank();
        if (!eligible) return false;
        String original = body;
        if ("ATTACHMENT".equals(item.source().origin())) {
            var matches = attachments.stream().filter(file -> file.getParseStatus() == AttachmentParseStatus.COMPLETED
                    && file.getFileName().equals(item.source().attachmentName())).toList();
            if (matches.size() != 1) return false;
            original = matches.getFirst().getExtractedText();
        }
        // An origin label alone does not prove the saved quotation belongs to this notice version.
        return original != null && original.replaceAll("\\s+", "").contains(item.source().excerpt().replaceAll("\\s+", ""));
    }

    private static boolean sameDocument(SubmissionDocument raw, String savedTitle, String savedStage) {
        boolean stage = raw.stage() == null || savedStage == null || raw.stage().equals(savedStage);
        String a = titleKey(raw.title()), b = titleKey(savedTitle);
        // Generic groups need explicit category/reference reconciliation, not a substring match.
        if (b.matches("(?:증빙|제출|구비)(?:서류|자료)") && !a.equals(b)) return false;
        return stage && (a.equals(b) || (b.length() >= 4 && a.contains(b))
                || (raw.appliesTo() != null && b.equals(key(raw.appliesTo()) + a))
                || (!raw.documentNames().isEmpty() && b.length() >= 4 && key(raw.source().excerpt()).contains(b)));
    }

    private static void collect(String text, String fileName, LinkedHashMap<String, SubmissionDocument> documents,
                                LinkedHashMap<String, SubmissionNote> notes) {
        if (text == null || text.isBlank()) return;
        boolean truncated = text.length() > MAX_TEXT;
        String bounded = text.substring(0, Math.min(text.length(), MAX_TEXT));
        var readings = new SubmissionTableReadings(bounded, fileName);
        var structured = StructuredSubmissionTable.read(bounded, fileName, readings);
        for (var note : structured.notes()) {
            String identity = note.text() + ":" + note.appliesTo();
            // Common wording can repeat in alternate attachments; scoped notes also need their row evidence.
            if (note.appliesTo() != null) identity += ":" + note.source();
            notes.putIfAbsent(identity, note);
        }
        var flat = FlatSubmissionTable.read(StructuredSubmissionTable.withoutTables(bounded), fileName);
        var rows = new ArrayList<>(structured.documents());
        rows.addAll(flat.documents());
        for (var item : rows) {
            String identity = titleKey(item.title()) + ":" + item.stage() + ":" + item.requirementLevel() + ":" + key(item.appliesTo());
            if ("제출서류 표 내 목록".equals(item.source().sectionTitle())) identity += ":" + key(GroupedSubmissionTable.comparisonQuote(item.source().excerpt()));
            documents.putIfAbsent(identity + readings.identifier(item), item);
        }
        bounded = flat.remainder();
        // Board bodies can be flattened into one line with parenthesized field labels.
        if (fileName == null) bounded = bounded.replaceAll("\\h+(?=[ㅇ○◦]\\h*[(（](?:제출|신청|접수|구비)\\h*(?:서류|자료|방법|기간)[)）])", "\n");
        String[] lines = bounded.replace('\u00a0', ' ').replaceAll("(?m)^\\h*-\\h*(?=[①-⑳])", "").replaceAll("([①-⑳])", "\n$1").split("\\R");
        Block block = null;
        String context = "";
        var precedingNotes = new ArrayList<String>();
        boolean blocked = false;
        String track = null;
        for (int i = 0; i < lines.length; i++) {
            String line = lines[i].strip();
            if (line.isBlank()) continue;
            if (line.startsWith("[파일:") || line.startsWith("[일부 원문 생략")) {
                // The final row may have lost an exception after a truncation/file boundary.
                block = null;
                blocked = true;
                track = null;
                continue;
            }
            if (BLOCKED.matcher(line).find()) {
                if (block != null) emit(block, fileName, documents, notes);
                block = null;
                blocked = true;
                track = null;
                continue;
            }
            var trackHeading = TRACK.matcher(line);
            if (trackHeading.matches()) track = trackHeading.group(1);
            var round = ROUND.matcher(line);
            if (!blocked && round.matches()) {
                if (block != null) emit(block, fileName, documents, notes);
                block = null;
                precedingNotes.clear();
                String scope = (track == null ? "" : track + " · ") + round.group(1);
                String[] items = round.group(2).split("\\h*[,，]?\\h*(?=[➊-➓])");
                for (String part : items) {
                    String title = part.replaceFirst("^[➊-➓]\\h*", "").strip();
                    if (title.length() > 180 || !(isDocument(title) || part.matches("^[➊-➓].+"))) continue;
                    String level = round.group(1).matches("본선|결선") ? "CONDITIONAL" : "MANDATORY";
                    var item = new SubmissionDocument(title, null, level, "EVALUATION", scope,
                            source(fileName, round.group(1) + " 제출물", line));
                    documents.putIfAbsent(titleKey(title) + ":EVALUATION:" + key(scope), item);
                }
                continue;
            }
            var heading = HEADING.matcher(line);
            boolean submissionHeading = heading.matches() && (heading.group(2).isBlank() || SubmissionListSyntax.reference(heading.group(2)) || isDocument(heading.group(2))
                    || !NumberedSubmissionList.items(heading.group(2)).isEmpty());
            if (submissionHeading && !blocked) {
                if (block == null || block.hasRows() || block.lines.stream().anyMatch(SubmissionPreferenceScope::introducesBonus)) {
                    if (block != null) {
                        emit(block, fileName, documents, notes);
                        precedingNotes.clear();
                    }
                    block = new Block(line, stage(heading.group(1), context), text);
                    block.lines.addAll(precedingNotes);
                    block.precedingNotes.addAll(precedingNotes);
                }
                if (!heading.group(2).isBlank() && !SubmissionListSyntax.reference(heading.group(2))) block.lines.add(heading.group(2));
                continue;
            }
            String unmarked = SubmissionListSyntax.unmarked(line);
            boolean caution = block != null && CAUTION.matcher(unmarked).find();
            boolean document = !caution && SubmissionListSyntax.document(line);
            boolean boundary = BOUNDARY.matcher(unmarked).find();
            boolean outline = OUTLINE.matcher(line).find();
            boolean numberedGap = block != null && outline && !boundary && !document
                    && (block.lastDocument.isEmpty() ? SubmissionListSyntax.firstNumber(line)
                    : SubmissionListSyntax.follows(block.lastDocument, line));
            if (block != null && (caution || numberedGap) && !SubmissionListSyntax.group(line)) {
                int resume = continuation(lines, i, block.lastDocument, caution);
                if (resume > i) {
                    // Intervening guidance is not a cell or a condition of either adjacent row.
                    for (int j = i; j < resume; j++) {
                        String note = lines[j].strip();
                        if (SubmissionNoteFormatter.actionable(note)) block.interveningNotes.add(note);
                    }
                    i = resume - 1;
                    continue;
                }
            }
            if (!document && !(block != null && SubmissionListSyntax.group(line))
                    && NumberedSubmissionList.items(line).isEmpty()
                    && (outline || boundary || caution)) {
                if (block != null) emit(block, fileName, documents, notes);
                block = null;
                context = line;
                precedingNotes.clear();
                continue;
            }
            if (block == null && line.length() <= 500 && (line.startsWith("*") || line.startsWith("※") || line.startsWith("◦"))
                    && line.contains("서류") && line.contains("제출")) {
                if (precedingNotes.size() == 3) precedingNotes.removeFirst();
                precedingNotes.add(line);
            } else if (block == null && !precedingNotes.isEmpty() && line.startsWith("- ")
                    && line.contains("동의") && line.contains("제출") && precedingNotes.getLast().contains("행정정보")) {
                precedingNotes.set(precedingNotes.size() - 1, precedingNotes.getLast() + "\n" + line);
            }
            if (block != null) {
                if (document) block.lastDocument = line;
                block.lines.add(line);
                block.size += line.length();
                if (block.size > MAX_BLOCK) block.invalid = true;
            }
        }
        if (block != null && !truncated) emit(block, fileName, documents, notes);
    }

    private static int continuation(String[] lines, int start, String previous, boolean caution) {
        String last = caution ? previous : lines[start].strip();
        if (SubmissionListSyntax.marker(last).isEmpty()) return -1;
        int remaining = MAX_BLOCK;
        for (int i = start + 1; i < lines.length; i++) {
            String line = lines[i].strip();
            remaining -= lines[i].length() + 1;
            if (remaining < 0) break;
            if (line.isEmpty()) continue;
            String text = SubmissionListSyntax.unmarked(line);
            if (CAUTION.matcher(text).find()) continue;
            if (BLOCKED.matcher(line).find() || BOUNDARY.matcher(text).find() || HEADING.matcher(line).matches()
                    || line.startsWith("[파일:") || line.startsWith("[일부 원문 생략")) break;
            if (SubmissionListSyntax.document(line)) return SubmissionListSyntax.follows(last, line) ? i : -1;
            if (!caution && SubmissionListSyntax.follows(last, line)) last = line;
            else if (OUTLINE.matcher(line).find()) break;
        }
        return -1;
    }

    private static final class Block {
        final String heading;
        final String stage;
        final String source;
        final List<String> lines = new ArrayList<>();
        final List<String> precedingNotes = new ArrayList<>();
        final List<String> interveningNotes = new ArrayList<>();
        String lastDocument = "";
        int size;
        boolean invalid;
        Block(String heading, String stage, String source) { this.heading = heading; this.stage = stage; this.source = source; }
        boolean hasRows() { return lines.stream().anyMatch(line -> SubmissionListSyntax.document(line) || !NumberedSubmissionList.items(line).isEmpty()); }
    }

    private static final class Row {
        final String original;
        final String title;
        final String listEvidence;
        final List<String> cells = new ArrayList<>();
        SubmissionDocument resolved;
        String scope;
        String group;
        String noteContext;
        Row(String original) { this(original, null); }
        Row(String original, String listEvidence) {
            this.original = original;
            this.title = SubmissionListSyntax.title(original);
            this.listEvidence = listEvidence;
        }
    }

    private record NoteCandidate(String text, Row owner) {}

    private static void emit(Block block, String fileName, LinkedHashMap<String, SubmissionDocument> documents,
                             LinkedHashMap<String, SubmissionNote> notes) {
        if (block.invalid || block.lines.isEmpty()) return;
        while (!block.lines.isEmpty() && block.lines.getLast().matches("\\d+")) block.lines.removeLast();
        var table = SubmissionContentTable.read(block.lines, block.heading, block.stage, fileName);
        if (table != null) {
            for (var document : table.documents()) {
                String identity = titleKey(document.title()) + ":" + document.stage() + ":" + document.requirementLevel() + ":" + key(document.appliesTo());
                documents.putIfAbsent(identity, document);
            }
            for (var note : table.notes()) notes.putIfAbsent(note.text() + ":" + block.stage, note);
            return;
        }
        var columns = new ArrayList<String>();
        var rows = new ArrayList<Row>();
        var shared = new ArrayList<String>();
        var candidates = new ArrayList<NoteCandidate>();
        for (String note : block.interveningNotes) candidates.add(new NoteCandidate(note, null));
        Row row = null;
        Row noteOwner = null;
        String group = null, groupMarker = "";
        for (String line : block.lines) {
            if (SubmissionListSyntax.group(line)) {
                group = CONDITIONAL.matcher(line).find() || EXEMPTION.matcher(line).find() ? line : null;
                groupMarker = SubmissionListSyntax.marker(line);
                row = null; noteOwner = null; continue;
            }
            if (group != null && !groupMarker.isEmpty() && groupMarker.equals(SubmissionListSyntax.marker(line))) group = null;
            var numbered = NumberedSubmissionList.items(line);
            if (line.matches("^[*※].*") || line.matches("^(?:모든|공통)\\h*서류.*") || (rows.isEmpty() && numbered.isEmpty() && line.contains("서류") && line.contains("제출") && !isDocument(line))) {
                shared.add(line);
                candidates.add(new NoteCandidate(line, noteOwner));
            } else if (!numbered.isEmpty()) {
                String evidence = block.heading.endsWith(line) ? block.heading : block.heading + "\n" + line;
                for (String name : numbered) {
                    row = new Row(name, evidence);
                    row.group = group;
                    rows.add(row);
                }
                noteOwner = row;
            } else if (SubmissionListSyntax.document(line)) {
                row = new Row(line);
                row.group = group;
                rows.add(row);
                noteOwner = row;
            } else if (row == null) {
                var names = COLUMN.matcher(line);
                if (names.replaceAll("").replaceAll("[\\h|]", "").isEmpty()) {
                    names.reset();
                    while (names.find()) columns.add(names.group());
                }
            } else {
                row.cells.add(line);
                if (line.matches("[0-9]+|구분|비고|.*(?:경우|택\\h*1|해당시제출).*") || SubmissionNoteFormatter.empty(line)) noteOwner = null;
            }
        }
        if (rows.isEmpty()) return;
        boolean accepted = false;
        for (var entry : rows) {
            String value = String.join("\n", entry.cells);
            List<String> markers = entry.cells.stream().flatMap(line -> List.of(line.strip().split("\\h+")).stream())
                    .filter(cell -> MARK.matcher(cell).matches()).toList();
            boolean matrix = !columns.isEmpty() || !markers.isEmpty();
            if (matrix && (columns.isEmpty() || markers.size() != columns.size()
                    || entry.cells.stream().anyMatch(line -> !line.matches("[○◯O●◎✓√X×✕✗\\h-]+")))) continue;
            var included = new ArrayList<String>();
            var excluded = new ArrayList<String>();
            if (matrix) {
                for (int i = 0; i < columns.size(); i++) {
                    (markers.get(i).matches("[○◯O●◎✓√o]") ? included : excluded).add(columns.get(i));
                }
                if (included.isEmpty()) continue;
            }
            String annotation = SubmissionListSyntax.annotation(entry.original);
            String instruction = (entry.group == null ? "" : entry.group + "\n") + entry.title + (annotation.isBlank() ? "" : "\n" + annotation)
                    + (matrix || value.isBlank() ? "" : "\n" + value);
            if (instruction.length() > 800 || instruction.matches(".*(?:예시|견본|참고용).*")) continue;
            boolean conditional = CONDITIONAL.matcher(instruction).find() || !excluded.isEmpty();
            if (EXEMPTION.matcher(instruction).find() && !conditional) continue;
            boolean optional = Pattern.compile("선택\\h*(?:제출|서류)|(?:제출|서류)\\h*(?:여부는|는)?\\h*선택"
                    + "|[（(\\[]\\h*선택\\h*[)）\\]]|(?m)^선택$").matcher(instruction).find();
            String level = optional ? "OPTIONAL" : conditional ? "CONDITIONAL" : "MANDATORY";
            if (instruction.contains("권장")) continue;
            var rowNotes = new ArrayList<String>();
            for (String note : shared) {
                boolean applies = titleKey(note).contains(titleKey(entry.title))
                        || note.matches(".*(?:모든|전체)\\h*서류.*")
                        || (block.precedingNotes.contains(note) && note.matches("(?s).*(?:아래|다음).{0,30}서류\\h*제출.*"));
                if (!applies) continue;
                rowNotes.add(note);
                if (note.contains("선택")) level = "OPTIONAL";
                else if (EXEMPTION.matcher(note).find() || CONDITIONAL.matcher(note).find()) level = "CONDITIONAL";
            }
            String appliesTo = matrix ? String.join(" · ", included) : conditional ? instruction : null;
            String detail = instruction + (rowNotes.isEmpty() ? "" : "\n" + String.join("\n", rowNotes));
            if (!excluded.isEmpty()) detail += "\n" + String.join(" · ", excluded) + ": 제출 대상 아님";
            String quote = (entry.listEvidence != null ? entry.listEvidence : block.heading + "\n"
                    + (columns.isEmpty() ? "" : String.join(" | ", columns) + "\n") + entry.original)
                    + (value.isBlank() ? "" : "\n" + value)
                    + (rowNotes.isEmpty() ? "" : "\n" + String.join("\n", rowNotes));
            if (!matrix && entry.listEvidence == null && (entry.group != null || !block.source.contains(quote))) {
                var parts = new ArrayList<String>();
                parts.add(entry.original); parts.addAll(entry.cells); parts.addAll(rowNotes);
                String rowPattern = String.join("\\s*", parts.stream().map(Pattern::quote).toList());
                if (entry.group != null) rowPattern = Pattern.quote(entry.group) + "[\\s\\S]{0,8000}?" + rowPattern;
                var exact = Pattern.compile(rowPattern).matcher(block.source);
                if (exact.find()) quote = exact.group();
                else if (entry.group == null && block.source.contains(entry.original)) quote = entry.original;
            }
            String title = entry.title;
            var actor = ACTOR.matcher(title);
            if ("CONDITIONAL".equals(level) && title.equals(appliesTo) && title.equals(detail) && actor.matches()) {
                appliesTo = actor.group(1);
                title = actor.group(2);
                detail = title;
            }
            var document = new SubmissionDocument(title, detail, level, block.stage, appliesTo,
                    source(fileName, block.heading, quote));
            String key = titleKey(title) + ":" + level + ":" + key(appliesTo);
            // Repeated generic lists do not erase a known stage; distinct known stages remain separate.
            boolean knownStage = documents.entrySet().stream().anyMatch(item -> item.getKey().startsWith(key + ":") && item.getValue().stage() != null);
            if (document.stage() != null) documents.remove(key + ":");
            if (document.stage() != null || !knownStage) documents.putIfAbsent(key + ":" + key(document.stage()), document);
            entry.noteContext = block.heading + "\n" + (columns.isEmpty() ? "" : String.join(" | ", columns) + "\n")
                    + entry.original + (matrix && !value.isBlank() ? "\n" + value : "");
            entry.resolved = document;
            entry.scope = entry.title + (included.isEmpty() ? "" : " · " + String.join(" · ", included));
            accepted = true;
        }
        if (accepted) {
            for (var candidate : candidates) {
                String note = candidate.text();
                if (!SubmissionNoteFormatter.actionable(note)) continue;
                Row owner = candidate.owner();
                // Explicitly named documents take precedence over proximity in a flattened table.
                var named = rows.stream().filter(item -> item.resolved != null && titleKey(note).contains(titleKey(item.title))).toList();
                boolean standalone = SubmissionNoteFormatter.selfContained(note);
                if (SubmissionNoteFormatter.common(note)) owner = null;
                else if (named.size() == 1) owner = named.getFirst();
                else if (standalone) owner = null;
                if (owner != null && owner.resolved == null) continue;
                if (owner == null && !standalone) continue;
                if (!standalone && named.isEmpty() && !SubmissionNoteFormatter.localCondition(note)) continue;
                String appliesTo = owner == null ? null : SubmissionNoteFormatter.label(owner.scope);
                String quote = (owner == null ? block.heading : owner.noteContext) + "\n" + note;
                String display = SubmissionNoteFormatter.format(note);
                String noteKey = display + ":" + appliesTo + ":" + block.stage;
                notes.putIfAbsent(noteKey, new SubmissionNote(display, appliesTo, source(fileName, block.heading, quote)));
            }
        }
    }

    private static RequirementSource source(String fileName, String heading, String quote) {
        return new RequirementSource(fileName == null ? "NOTICE_BODY" : "ATTACHMENT", fileName, heading, null, quote);
    }

    static boolean isDocument(String line) {
        if (line.matches("^[*※].*")) return false;
        return TITLE.matcher(cleanTitle(line)).matches();
    }

    static String cleanTitle(String text) {
        String title = PREFIX.matcher(text.strip()).replaceFirst("");
        title = REFERENCE.matcher(title).replaceFirst("");
        return title.replace("“", "").replace("”", "").replace("\"", "").strip();
    }

    static String stage(String heading, String context) {
        String value = heading.matches(".*(?:신청|접수|협약|선정|평가).*") ? heading : context;
        if (value.matches(".*(?:협약|계약).*(?:시|체결|단계|서류).*")) return "AGREEMENT";
        if (value.matches(".*선정\\h*(?:후|이후).*")) return "POST_SELECTION";
        if (value.matches(".*평가\\h*(?:시|단계).*")) return "EVALUATION";
        if (value.matches(".*(?:신청|접수).*")) return "APPLICATION";
        return null;
    }

    private static String canonicalTitle(String text) {
        return titleKey(cleanTitle(text).replaceFirst("^(?:양식|서류|서식)\\s*\\d+[.)]\\s*", "")
                .replaceAll("\\s*[（(](?:원본|사본|한글파일|PDF|HWPX?)[)）]", ""));
    }

    private static String titleKey(String text) {
        return key(cleanTitle(text).replaceAll("\\h*(?:각\\h*)?\\d+\\h*(?:부|매)(?=$|\\h|[（(])", ""));
    }

    private static String key(String text) {
        return text == null ? "" : Normalizer.normalize(text, Normalizer.Form.NFKC).replaceAll("[\\s\\p{Punct}“”‘’·ㆍ]", "").toLowerCase(java.util.Locale.ROOT);
    }
}
