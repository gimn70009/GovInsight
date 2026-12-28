import type { ReactElement } from 'react'
import type { BusinessTypeCode, NoticeNatureCode } from '../api/types'

type IllustrationCode = BusinessTypeCode | NoticeNatureCode
const tint = '#e9f2ff'
const paper = '#fff'

const noticeDrawings: Record<NoticeNatureCode, ReactElement> = {
  DEMAND_SURVEY: <>
    <rect x="74" y="9" width="36" height="39" rx="4" fill={tint} />
    <rect x="78" y="13" width="28" height="31" rx="2" fill={paper} />
    <path d="M85 13V8h4a3 3 0 0 1 6 0h4v5Z" fill={tint} />
    <path d="m82 21 2 2 4-5m-6 11 2 2 4-5m-6 11 2 2 4-5M92 21h9m-9 8h9m-9 8h5" />
    <path d="m104 40 17-22a2 2 0 0 1 3-.4l3 2.4a2 2 0 0 1 .3 3l-17 22-8 3Z" fill={paper} />
    <path d="m104 40 14-18 6 5-14 18Z" fill={tint} />
  </>,
  AWARD: <>
    <path d="m90 29-8 18 9-3 4 4 6-16m5-3 8 18-9-3-4 4-6-16" fill={tint} />
    <circle cx="98" cy="20" r="16" fill={paper} />
    <circle cx="98" cy="20" r="12.5" fill={tint} />
    <path d="m98 12 2.5 5 5.5.8-4 4 .9 5.5-4.9-2.6-4.9 2.6.9-5.5-4-4 5.5-.8Z" fill={paper} />
    <path d="M79 36q-10-7-8-19m5 16-7-2m4-4 3-6m-4 4-5-4m50 15q10-7 8-19m-5 16 7-2m-4-4-3-6m4 4 5-4" />
  </>,
  RESULT: <>
    <path d="M77 6h24l10 10v29a3 3 0 0 1-3 3H77a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3Z" fill={paper} />
    <path d="M101 6v10h10Z" fill={tint} />
    <path d="M82 16h11m-11 8h19m-19 7h13m-13 7h10" />
    <circle cx="114" cy="34" r="14" fill={tint} />
    <path d="m107 34 5 5 9-10" strokeWidth="2.3" />
  </>,
  REGULATION: <>
    <path d="M68 15h60v31q-16-3-30 2-14-5-30-2Z" fill={tint} />
    <path d="M72 10q14-3 26 3 12-6 26-3v31q-14-3-26 3-12-6-26-3ZM98 13v31" fill={paper} />
    <path d="M78 18q7-1 14 1m-14 6q7-1 14 1m-14 6q7-1 14 1m12-6q7-2 14-1m-14 8q7-2 14-1" />
    <path d="M108 9V7h9v14l-4.5-3-4.5 3Z" fill={tint} />
  </>,
  CONTEST: <>
    <path d="M82 13H70q0 15 17 16m27-16h12q0 15-17 16M94 33v5l-5 5h18l-5-5v-5" fill={paper} />
    <path d="M82 9h32c0 15-6 26-16 26S82 24 82 9Z" fill={tint} />
    <rect x="79" y="5" width="38" height="5" rx="2.5" fill={paper} />
    <rect x="85" y="43" width="26" height="5" rx="1.5" fill={tint} />
    <path d="m98 14 2.3 4.6 5.1.7-3.7 3.6.9 5.1-4.6-2.4-4.6 2.4.9-5.1-3.7-3.6 5.1-.7Z" fill={paper} />
  </>,
  DESIGNATION_RECRUITMENT: <>
    <path d="M68 48v-9h14v-9h21v9h20v9Z" fill={tint} />
    <path d="M89 30V6m-7 33v9m21-9v9" />
    <path d="M89 7c10-7 20 6 32 0v17c-12 6-22-7-32 0Z" fill={paper} />
    <path d="m99 15 4 4 7-7" />
  </>,
  ADMINISTRATIVE: <>
    <path d="M69 43h30v5H69Zm4 0v-5h22v5" fill={tint} />
    <g transform="rotate(-36 95 19)">
      <path d="M80 9h30v20H80Z" fill={tint} />
      <rect x="76" y="6" width="6" height="26" rx="2" fill={paper} />
      <rect x="108" y="6" width="6" height="26" rx="2" fill={paper} />
      <path d="M92 29h6v6h-6Z" fill={paper} />
      <rect x="91" y="35" width="8" height="18" rx="3" fill={tint} />
    </g>
  </>,
  BRIEFING: <>
    <rect x="82" y="8" width="46" height="30" rx="2" fill={paper} />
    <path d="M80 6h50v5H80ZM100 48l5-10 5 10" fill={tint} />
    <path d="M106 30v-5m6 5V20m6 10V16m-16 15h20" />
    <circle cx="78" cy="21" r="6" fill={tint} />
    <path d="M68 48V36q0-7 8-7h9l12-8 3 5-12 10-2 1v11" fill={tint} />
    <path d="M74 48V37m25-14 7-7" />
  </>,
  GENERAL: <>
    <path d="m81 32 4 15h9l-5-15" fill={tint} />
    <rect x="69" y="21" width="12" height="11" rx="4" fill={paper} />
    <path d="M79 18h15q10-1 21-10v36q-11-9-21-9H79Z" fill={tint} />
    <path d="M94 18v17m21-18a9 9 0 0 1 0 18m11-9h5m-7-8 5-4m-5 20 5 4" />
    <rect x="111" y="6" width="5" height="40" rx="2.5" fill={paper} />
  </>,
  SUPPORT: <>
    <path d="M98 30q-1-14 10-17" />
    <path d="M99 21q0-15 20-15-2 17-20 15Zm-1 2Q79 24 79 9q17 1 19 14Z" fill={tint} />
    <path d="M78 33q7-6 15-2l4 2h10q6 0 4 5l12-7q5-2 6 3l-19 12q-3 2-8 1l-24-5Z" fill={paper} />
    <path d="M96 39h12l3-1" />
    <rect x="68" y="29" width="11" height="17" rx="2" fill={tint} />
  </>,
  OPERATOR: <>
    <path d="M70 48V14l20-8 20 8v34Z" fill={paper} />
    <path d="M83 48V36h14v12M77 20h4m7 0h4m7 0h4m-26 8h4m7 0h4m7 0h4" fill={tint} />
    <path d="m114 20 6 0 1 4 4 2 4-1 3 6-3 3v4l3 3-3 5-4-1-4 2h-8l-4-2-4 1-3-5 3-3v-4l-3-3 3-6 4 1 4-2Z" fill={tint} />
    <circle cx="117" cy="35" r="6" fill={paper} />
  </>,
  PROCUREMENT: <>
    <path d="M68 44V14a3 3 0 0 1 3-3h13l6 6h22v27Z" fill={tint} />
    <path d="M82 33V7h28v26Z" fill={paper} />
    <path d="M88 14h16m-16 6h10" />
    <path d="m68 45 6-19h44l-6 19Z" fill={tint} />
    <path d="m105 40 18-22 6 5-18 22-9 3Z" fill={paper} />
    <path d="m105 40 6 5m9-23 6 5" />
  </>,
}

const drawings: Record<IllustrationCode, ReactElement> = {
  ...noticeDrawings,
  COST_RELIEF: <>
    <path d="M67 14h60v12a6 6 0 0 0 0 12v9H67v-9a6 6 0 0 0 0-12Z" fill={tint} />
    <path d="M111 15v31" strokeDasharray="3 4" />
    <circle cx="90" cy="30" r="12" fill={paper} />
    <path d="m84 26 3 8 3-8 3 8 3-8m-13 4h14" />
  </>,
  QUALIFICATION: <>
    <rect x="69" y="11" width="53" height="35" rx="4" fill={paper} />
    <circle cx="84" cy="24" r="5" fill={tint} />
    <path d="M75 38c0-10 18-10 18 0Zm24-17h15m-15 6h8" />
    <circle cx="119" cy="36" r="12" fill={tint} />
    <path d="m114 36 4 4 7-8" />
  </>,
  WORK_EXPERIENCE: <>
    <path d="M76 12h26v35H70V18Z" fill={paper} />
    <path d="M77 22h17m-17 6h13m-13 6h10" />
    <rect x="94" y="22" width="36" height="25" rx="3" fill={tint} />
    <path d="M106 22v-5h12v5m-24 8 18 5 18-5" />
    <rect x="109" y="32" width="6" height="6" rx="1" fill={paper} />
  </>,
  DATA: <>
    <path d="M70 14v26a18 7 0 0 0 36 0V14" fill={tint} />
    <ellipse cx="88" cy="14" rx="18" ry="7" fill={paper} />
    <path d="M70 23a18 7 0 0 0 36 0m-36 9a18 7 0 0 0 36 0" />
    <path d="M110 27h16l-5-5m5 5-5 5m5 7h-16l5-5m-5 5 5 5" />
  </>,
  INTERNATIONAL: <>
    <circle cx="97" cy="27" r="20" fill={paper} />
    <ellipse cx="97" cy="27" rx="9" ry="20" />
    <path d="M77 27h40M81 15q16 7 32 0M81 39q16-7 32 0" />
    <path d="M71 39Q64 19 97 27t29-11" strokeDasharray="3 3" />
    <circle cx="71" cy="39" r="5" fill={tint} />
    <circle cx="124" cy="13" r="5" fill={tint} />
  </>,
  NETWORKING: <>
    <path d="M76 36 99 13l23 23ZM99 13v23" strokeDasharray="3 3" />
    <circle cx="76" cy="36" r="10" fill={paper} />
    <circle cx="122" cy="36" r="10" fill={paper} />
    <circle cx="99" cy="14" r="10" fill={tint} />
    <circle cx="99" cy="12" r="3" /><circle cx="76" cy="34" r="3" /><circle cx="122" cy="34" r="3" />
    <path d="M93 21q6-10 12 0m-35 22q6-10 12 0m34 0q6-10 12 0" />
  </>,
  COMPREHENSIVE: <>
    <path d="m69 33 29-12 29 12-29 13Z" fill={tint} />
    <path d="m69 25 29-12 29 12-29 13Z" fill={paper} />
    <path d="m69 17 29-12 29 12-29 13Z" fill={tint} />
    <path d="M91 17h14m-7-4v8" />
  </>,
  ADOPTION: <>
    <rect x="63" y="40" width="70" height="8" rx="4" fill={tint} />
    <path d="M69 40v-3.5a2 2 0 0 1 2-2h19a2 2 0 0 1 2 2V40M75 34.5l4-14.2 7 1.9 1.5 12.3" fill={tint} />
    <path d="m80 16 18-11 5 8-17.5 11ZM104.5 6l15 11-3.8 5-16-9Z" fill={tint} />
    <circle cx="82.5" cy="20" r="5.6" fill={paper} />
    <circle cx="82.5" cy="20" r="1.65" />
    <circle cx="101.5" cy="9" r="5.3" fill={paper} />
    <circle cx="101.5" cy="9" r="1.45" />
    <circle cx="117.5" cy="19.5" r="3.6" fill={paper} />
    <path d="M117.5 23v2m-5 5-1.5-2.5 3.5-2.5h6l3.5 2.5-1.5 2.5" />
    <rect x="112.5" y="31" width="10" height="9" rx="1.2" fill={tint} />
    <path d="M117.5 31v3M70 44h1m9 0h1m9 0h1m9 0h1m9 0h1m9 0h1m6 0h1" />
  </>,
  RND: <>
    <path d="M81 7v14L68 42q-3 6 4 6h29q6 0 3-6L91 21V7" fill={paper} />
    <path d="M76 29q6-3 11 0t9 0l8 13q3 6-3 6H72q-7 0-4-6Z" fill={tint} />
    <path d="M78 7h16M81 14h4m-4 5h3M112 16l10 6v12l-10 6-10-6V22Z" />
    <path d="m122 22 7-4m-7 16 7 4m-17-22v-6" />
    <circle cx="112" cy="7" r="3" fill={tint} /><circle cx="131" cy="39" r="2.5" fill={tint} />
    <circle cx="81" cy="38" r="2" /><circle cx="90" cy="34" r="1" />
  </>,
  DEMONSTRATION: <>
    <rect x="67" y="9" width="56" height="33" rx="4" fill={paper} />
    <path d="M68 35h54v4l-3 3H70l-2-3ZM89 42v6h12v-6" fill={tint} />
    <path d="M82 48h26M74 24h8l4-7 6 13 5-9 3 3h10" />
    <circle cx="120" cy="36" r="12" fill={tint} /><path d="m115 36 4 4 7-8" />
  </>,
  COMMERCIALIZATION: <>
    <path d="m68 23 18-9 18 9v17l-18 8-18-8Z" fill={paper} />
    <path d="m86 31 18-8v17l-18 8Z" fill={tint} />
    <path d="m68 23 18 8m-9-12 18 8v7l3-1.5V26l-18-9M73 36l6 3" />
    <path d="M110 32V17h-5l11-11 11 11h-5v11" fill={tint} />
    <path d="M116 25v12m6-4v8m-12-4v5" />
  </>,
  CERTIFICATION: <>
    <rect x="75" y="6" width="36" height="42" rx="3" fill={paper} />
    <path d="M83 14h19m-19 7h15m-15 6h12m-12 13h9" />
    <path d="m106 34-4 13 7-3 4 3 3-12 4 12 4-4 6 2-6-14" fill={tint} />
    <circle cx="115" cy="26" r="12" fill={paper} />
    <circle cx="115" cy="26" r="9" fill={tint} /><path d="m111 26 3 3 5-6" />
  </>,
  MARKET: <>
    <path d="M71 21h51v27H71Z" fill={paper} />
    <path d="M73 8h47l7 13H66Z" fill={tint} />
    <path d="M66 21a6 6 0 0 0 12 0 6 6 0 0 0 12 0 6 6 0 0 0 12 0 6 6 0 0 0 12 0 6 6 0 0 0 12 0M78 21l4-13m8 13 1-13m11 13-1-13m13 13-4-13" fill={paper} />
    <path d="M79 48V32h12v16m7-16h17v10H98Z" fill={tint} />
  </>,
  EXPORT: <>
    <circle cx="95" cy="28" r="20" fill={tint} />
    <ellipse cx="95" cy="28" rx="9" ry="20" />
    <path d="M75 28h40M79 16q16 7 32 0M79 40q16-7 32 0" />
    <path d="M76 27C48 46 94 42 122 17" strokeDasharray="3 3" />
    <path d="m102 13 26-8-10 25-4-10Z" fill={paper} /><path d="M114 20 128 5" />
  </>,
  FINANCE: <>
    <path d="M69 48V34h10v14m5 0V25h10v23m5 0V18h10v30" fill={tint} />
    <path d="m68 26 15-12 8 3 17-12m-9 0h9v8" />
    <circle cx="116" cy="34" r="14" fill={paper} />
    <circle cx="116" cy="34" r="11" fill={tint} />
    <path d="m110 29 3 10 3-9 3 9 3-10m-13 5h14" />
  </>,
  INVESTMENT: <>
    <path d="M68 46V13h54v33Z" fill={paper} />
    <path d="m74 36 12-12 8 6 12-12m-7 0h7v7" />
    <path d="M67 8h57v5H67Z" fill={tint} />
    <circle cx="117" cy="36" r="12" fill={tint} />
    <path d="M117 28v16m-6-8h12" />
  </>,
  WORKFORCE: <>
    <rect x="68" y="16" width="50" height="32" rx="4" fill={paper} />
    <path d="M85 16v-6h16v6M68 25l22 6h6l21-6" />
    <rect x="90" y="28" width="6" height="7" rx="1" fill={tint} />
    <circle cx="118" cy="19" r="12" fill={tint} />
    <circle cx="118" cy="16" r="3.5" fill={paper} />
    <path d="M111 28v-2q7-12 14 0v2" fill={paper} />
  </>,
  EDUCATION: <>
    <path d="M70 40h44v8H70a4 4 0 0 1 0-8Z" fill={paper} />
    <path d="M76 32h44v8H76a4 4 0 0 1 0-8Z" fill={tint} />
    <path d="M73 44h33m-27-8h28M85 17v9q14 8 28 0v-9" fill={paper} />
    <path d="m73 14 26-9 27 9-27 9Z" fill={tint} />
    <path d="m99 14 24 2v10m0 4-2 6h4l-2-6" /><circle cx="123" cy="28" r="2" fill={paper} />
  </>,
  ADVISORY: <>
    <path d="M70 8h37a4 4 0 0 1 4 4v18a4 4 0 0 1-4 4H86l-10 8v-8h-6a4 4 0 0 1-4-4V12a4 4 0 0 1 4-4Z" fill={paper} />
    <path d="M75 17h25m-25 7h14" />
    <path d="M99 22h27a4 4 0 0 1 4 4v12a4 4 0 0 1-4 4h-3v6l-9-6H99a4 4 0 0 1-4-4V26a4 4 0 0 1 4-4Z" fill={tint} />
    <path d="M105 32h1m6 0h1m6 0h1" strokeWidth="3" />
  </>,
  IP: <>
    <path d="M81 38c0-10-9-9-9-19a15 15 0 1 1 30 0c0 10-9 10-9 19Z" fill={tint} />
    <path d="M85 37V25l-4-5m8 17V25l4-5m-12 22h12m-10 5h8M64 18h3m39-5 4-3M67 8l3 3" />
    <path d="m115 17 14 5v7q0 12-14 19-14-7-14-19v-7Z" fill={paper} />
    <path d="m109 31 4 4 8-9" />
  </>,
  STARTUP: <>
    <path d="M91 30Q98 8 125 5q-2 27-26 33Z" fill={paper} />
    <path d="m93 25-13-1 7-7 12-1m5 20-1 11 8-7 1-9M112 8l10 10" fill={tint} />
    <circle cx="108" cy="21" r="4" fill={tint} />
    <path d="m89 34-13 12m18-8-7 7m-4-14-9 8" />
  </>,
  TRANSFER: <>
    <rect x="67" y="17" width="23" height="23" rx="4" fill={tint} />
    <rect x="106" y="17" width="23" height="23" rx="4" fill={paper} />
    <path d="M76 17v-7h38l-5-5m5 5-5 5m11 25v7H82l5-5m-9-19v11m-6-5h12m28 0h11" />
  </>,
  SAFETY: <>
    <path d="M68 38q0-25 24-25t24 25Z" fill={tint} />
    <path d="M86 29V10h12v19M78 17l3 11m25-11-3 11" fill={paper} />
    <rect x="64" y="37" width="55" height="7" rx="3" fill={paper} />
    <path d="m118 18 13 5v7q0 12-13 18-13-6-13-18v-7Z" fill={paper} />
    <path d="m112 31 5 5 7-9" />
  </>,
  SURVEY: <>
    <path d="M76 6h24l10 10v29q0 3-3 3H76q-3 0-3-3V9q0-3 3-3Z" fill={paper} />
    <path d="M100 6v10h10M81 15h11M81 36v-7m6 7V24m6 12V20M81 40h15" />
    <path d="m120 37 10 9" strokeWidth="4" />
    <circle cx="112" cy="29" r="12" fill={tint} />
    <path d="m105 32 5-5 4 3 5-6" />
  </>,
  SPACE: <>
    <path d="M70 48V22h14V10l24-5v43Z" fill={paper} />
    <path d="M108 48V20h15v28M91 48V38h10v10" fill={tint} />
    <path d="M84 22v26m-8-19h2m-2 6h2m-2 6h2M91 16h2m6 0h2m-10 7h2m6 0h2m-10 7h2m6 0h2m13-3h3m-3 7h3" />
    <path d="M127 48V38m-6-2a6 6 0 1 1 12 0v2a6 6 0 1 1-12 0Z" fill={tint} />
  </>,
}

export function BusinessTypeIllustration({ code }: { code: IllustrationCode }) {
  return <span className="business-summary__type-art" aria-hidden="true">
    <svg viewBox="0 0 150 56" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <g stroke="#94bafa">
        <path d="M3 32h18l8-8h17m-31 19h28l7-7h11m-23-23h20l4 4h8" strokeDasharray="3 4" />
        <circle cx="4" cy="32" r="2.3" /><circle cx="15" cy="43" r="2.3" /><circle cx="37" cy="13" r="2.3" />
        <path d="M131 16h8m-4-4v8M58 5h5m-2.5-2.5v5M48 48h96" />
      </g>
      {drawings[code] ?? noticeDrawings.GENERAL}
    </svg>
  </span>
}
