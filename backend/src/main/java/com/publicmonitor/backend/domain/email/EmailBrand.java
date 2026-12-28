package com.publicmonitor.backend.domain.email;

import java.io.IOException;
import java.util.Base64;
import org.springframework.core.io.ClassPathResource;

/** Embedded branding shared by both report email formats. */
public final class EmailBrand {
    public static final String CONTENT_ID = "govinsight-brand";
    public static final String RESOURCE = "brand/govinsight-logo.png";

    private EmailBrand() {}

    /** The browser has no access to the MIME attachment referenced by the stored email. */
    public static String previewHtml(String html) {
        if (html == null || html.isBlank()) return null;
        String source = "src=\"cid:" + CONTENT_ID + "\"";
        if (!html.contains(source)) return html;
        try {
            byte[] logo = new ClassPathResource(RESOURCE).getContentAsByteArray();
            return html.replace(source, "src=\"data:image/png;base64," + Base64.getEncoder().encodeToString(logo) + "\"");
        } catch (IOException missingLogo) {
            return html.replace(source, "");
        }
    }

    public static String html() {
        return """
                <img src="cid:govinsight-brand" width="160" height="40" alt="GovInsight" style="display:block;width:160px;height:40px;border:0">
                """;
    }
}
