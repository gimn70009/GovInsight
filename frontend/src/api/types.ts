export interface ApiResponse<T> {
  isSuccess: boolean
  timestamp: string
  code: string
  httpStatus: number
  message: string
  data: T
}

export interface PageResponse<T> {
  content: T[]
  page: number
  size: number
  totalElements: number
  totalPages: number
  first: boolean
  last: boolean
}

export interface LoginResponse {
  accessToken: string
  tokenType: string
  expiresIn: number
}

export interface MonitoringSource {
  sourceId: number
  organizationName: string
  boardName: string
  description: string | null
  listUrl: string
  urlIncludePattern: string | null
  detailFetchCount: number
  enabled: boolean
  createdAt: string
  updatedAt: string
}

export interface MonitoringSourceSettings {
  sourceId: number
  detailFetchCount: number
  enabled: boolean
}

export type RunStatus = 'REQUESTED' | 'ACCEPTED' | 'RUNNING' | 'COLLECTED' | 'COMPLETED' | 'FAILED'

export interface MonitoringRun {
  runId: number
  requestedAt: string
  triggerType: 'MANUAL' | 'SCHEDULED'
  status: RunStatus
  totalSourceCount: number
  detectedDocumentCount: number
  warningCount: number
  reportTitle: string | null
}

export interface MonitoringRunWarnings {
  runId: number
  warningCount: number
  warnings: Array<{
    stage: 'SOURCE_COLLECTION' | 'ATTACHMENT_READ' | 'LEGACY_DETAILS_UNAVAILABLE'
    organizationName: string | null
    boardName: string | null
    documentTitle: string | null
    fileName: string | null
    message: string
    count: number
  }>
}

export interface CreateMonitoringRunResponse {
  runId: number
  status: RunStatus
  triggerType: 'MANUAL' | 'SCHEDULED'
  totalSourceCount: number
  requestedAt: string
}

export type MonitoringScheduleFrequency = 'DAILY' | 'WEEKDAYS' | 'CUSTOM'
export type Weekday = 'MONDAY' | 'TUESDAY' | 'WEDNESDAY' | 'THURSDAY' | 'FRIDAY' | 'SATURDAY' | 'SUNDAY'

export interface MonitoringSchedule {
  enabled: boolean
  frequency: MonitoringScheduleFrequency
  executionTime: string
  customDays: Weekday[]
  pendingScheduledAt: string | null
}

export type MonitoringSchedulePayload = Omit<MonitoringSchedule, 'pendingScheduledAt'>

export type Importance = 'HIGH' | 'NORMAL' | 'LOW'
export type OpportunityPriority = 'HIGH' | 'NORMAL' | 'LOW'

export interface DocumentPageResponse extends PageResponse<DocumentDetection> {
  priorityCounts: Record<'all' | Lowercase<OpportunityPriority>, number>
}
export type ChangeType = 'NEW_DOCUMENT' | 'UPDATED_DOCUMENT' | 'UNCHANGED_DOCUMENT'

export type DocumentAnalysisStatus = 'PENDING' | 'COMPLETED' | 'FAILED'
export type AnalysisAction = 'CHECKING' | 'ANALYZED' | 'REANALYZING' | 'REANALYZED' | 'REUSED' | 'REANALYSIS_FAILED'

export interface DocumentDetection {
  analysisStatus: DocumentAnalysisStatus
  analysisAction?: AnalysisAction | null
  runId: number
  detectionId: number
  documentId: number
  versionId: number
  organizationName: string
  boardName: string
  title: string
  changeType: ChangeType
  attachmentCount: number
  importance: Importance | null
  opportunityScore: number | null
  opportunityPriority: OpportunityPriority | null
  lastCheckedAt: string
}

export type OpportunityDimensionType =
  | 'COMPANY_FIT'
  | 'BUSINESS_VALUE'
  | 'FEASIBILITY'
  | 'URGENCY'

export interface OpportunityAssessment {
  settingsRevision?: number
  weights?: number[]
  totalScore: number
  priority: OpportunityPriority
  dimensions: Array<{
    type: OpportunityDimensionType
    score: number
    reason: string
  }>
}

export interface StrategyCapabilityMatch {
  companyEvidenceId?: string | null
  confirmedFact: string
  strategicInterpretation: string
}

export interface ProposalPlan {
  goal?: string | null
  steps: Array<{ title: string; detail: string }>
  outcome?: string | null
  roles: Array<{ participant: string; responsibility: string; discussion: string }>
  writing: Array<{ title: string; detail: string; evaluationCriterion?: string | null }>
  actions: Array<{ title: string; detail: string; suggestedOwner: string; material: string; completionCriterion?: string | null }>
}

export interface DocumentAnalysis {
  businessSummary?: { purpose: string | null; supportScale: string | null } | null
  applicationDeadline?: string | null
  summary: string
  keyPoints: string[]
  importance: Importance
  reason: string
  eligibility: 'ELIGIBLE' | 'INELIGIBLE' | 'REVIEW_REQUIRED'
  favorableOrNot: 'FAVORABLE' | 'UNFAVORABLE' | 'NEUTRAL' | 'NOT_APPLICABLE' | 'REVIEW_REQUIRED'
  proposal: {
    sections: Array<{ title: string; body: string }>
    documentType: 'GENERAL_NOTICE' | 'BUSINESS_NOTICE' | 'PROPOSAL_REQUEST' | 'REVIEW_REQUIRED'
    draftStatus: 'NOT_APPLICABLE' | 'READY' | 'REVIEW_REQUIRED' | 'NOT_RECOMMENDED' | 'GENERATING' | 'STRATEGY_READY'
    draftReason: string
    sourceAttachmentNames: string[]
    templateSections: string[]
    draftSections: Array<{ title: string; body: string }>
    usesDemoProfile?: boolean
    preparationSchemaVersion?: number
    preparation: {
      meetingAgenda: string[]
      submissionReviewNotes?: string[] | null
      eligibilityChecklist: ProposalPreparationItem[]
      submissionDocuments: ProposalPreparationItem[]
      applicationDeadline?: string | null
      strategy: {
        plan?: ProposalPlan | null
        keyPhrases?: Partial<Record<'strategy' | 'idea' | 'roles' | 'materials' | 'actions' | 'agenda' | 'stops', string[]>> | null
        decision?: 'GO' | 'CONDITIONAL_GO' | 'HOLD' | 'NO_GO' | null
        decisionReason?: string | null
        recommendedProject?: string | null
        recommendedParticipation?: string | null
        alternativeParticipation?: string | null
        capabilityMatches?: StrategyCapabilityMatch[] | null
        criticalGaps?: Array<{
          gap: string
          nextAction: string
          owner: string
          targetTiming: string
          workType?: ProposalWorkType | null
          estimatedBusinessDays?: number | null
          targetDate?: string | null
          scheduleBasis?: string | null
        }> | null
        stopCriteria?: Array<{ type: 'OFFICIAL_REQUIREMENT' | 'INTERNAL_RECOMMENDATION'; condition: string; rationale: string }> | null
      }
    } | null
  }
  opportunity: OpportunityAssessment | null
}

export interface ProposalPreparationItem {
  title: string
  detail: string
  nextAction: string
  requirementLevel?: 'MANDATORY' | 'CONDITIONAL' | 'OPTIONAL' | 'RECOMMENDED' | null
  stage?: 'APPLICATION' | 'EVALUATION' | 'POST_SELECTION' | 'AGREEMENT' | 'EXECUTION' | 'REPORTING' | null
  appliesTo?: string | null
  source?: {
    origin: 'NOTICE_BODY' | 'ATTACHMENT' | 'COMPANY_PROFILE' | 'COMPANY_INPUT' | 'AI_RECOMMENDATION'
    attachmentName?: string | null
    attachmentUrl?: string | null
    preferredPdf?: { fileName: string; downloadUrl: string; location: string | null } | null
    sectionTitle: string
    location?: string | null
    excerpt: string
  } | null
  companyEvidenceLevel?:
    | 'OFFICIAL_DOCUMENT'
    | 'USER_CONFIRMED'
    | 'OFFICIAL_WEBSITE'
    | 'PUBLIC_INFORMATION'
    | 'UNKNOWN'
    | null
  readinessScore?: number | null
  conditionScore?: number | null
  evidenceScore?: number | null
  scheduleScore?: number | null
  workType?: ProposalWorkType | null
  estimatedBusinessDays?: number | null
  scoreBasis?: string[] | null
}

export type ProposalWorkType =
  | 'INTERNAL_CONFIRMATION'
  | 'EXTERNAL_CONFIRMATION'
  | 'DOCUMENT_ISSUANCE'
  | 'CERTIFICATION'
  | 'SIGNATURE_SEAL'
  | 'BUDGET_REVIEW'
  | 'PROPOSAL_WRITING'
  | 'TECHNICAL_PLANNING'
  | 'DOMESTIC_PARTNER'
  | 'INTERNATIONAL_PARTNER'
  | 'LEGAL_CONTRACT'
  | 'OTHER'

export interface DocumentAttachment {
  fileName: string
  fileExtension: string
  fileSize: number | null
  parseStatus: 'COMPLETED' | 'FAILED' | 'UNSUPPORTED'
  downloadUrl: string
}

export interface ResponsibleOrganization {
  name: string
  role: string
  sourceType: 'NOTICE_BODY' | 'ATTACHMENT'
  attachmentName: string | null
  excerpt: string
}

export type SubmissionDocument = Pick<ProposalPreparationItem, 'title' | 'detail' | 'requirementLevel' | 'stage' | 'appliesTo' | 'source'> & {
  documentNames?: string[]
  conditions?: string[]
  formats?: string[]
}

export interface SubmissionGuide {
  notesStatus?: 'PENDING' | 'READY' | 'PARTIAL' | 'UNAVAILABLE'
  documents: SubmissionDocument[]
  notes: { text: string; appliesTo?: string | null; source: ProposalPreparationItem['source'] }[]
}

export type ParticipationReviewReason = 'TABLE_MAPPING_UNCLEAR' | 'CLASSIFICATION_UNCLEAR' | 'SOURCE_CONTEXT_UNCONFIRMED'
  | 'MIXED_REQUIREMENT' | 'PREFERENCE_NEGATED' | 'INCOMPLETE_TEXT' | 'CONFLICTING_CRITERIA'

export interface ParticipationCondition {
  reviewReason?: ParticipationReviewReason | null
  kind: 'MANDATORY' | 'FUNDING' | 'PREFERENCE' | 'DEDUCTION' | 'EXCLUSION' | 'REVIEW_REQUIRED'
  category: string
  text: string
  scope: string | null
  details: string[]
  source: NonNullable<ProposalPreparationItem['source']>
}

export interface ParticipationRule {
  reviewReason?: ParticipationReviewReason | null
  section: 'APPLICATION_GUIDANCE' | 'BASIC' | 'ELIGIBILITY' | 'EVIDENCE' | 'FUNDING' | 'TARGETED' | 'EXCLUSION' | 'PREFERENCE' | 'DEDUCTION' | 'REVIEW'
  label: string
  text: string
  scope: string | null
  audience: string | null
  details: string[]
  exceptions: string[]
  guidance: string[]
  outcomes: { variant: string; status: 'ELIGIBLE' | 'INELIGIBLE' }[]
  sources: NonNullable<ProposalPreparationItem['source']>[]
}

export interface ParticipationCriterionEntry {
  supportingQuotes?: string[]
  displayStatus?: 'VERIFIED' | 'REVIEW_REQUIRED' | 'EVIDENCE_ONLY'
  rule: ParticipationRule
  context: string | null
  relation: 'LINKED' | 'ALTERNATIVE' | null
  relatedCriteria: string[]
}
export interface ParticipationCriterionRow {
  code: string
  label: string
  status: 'STATED' | 'NOT_STATED' | 'REVIEW_REQUIRED'
  entries: ParticipationCriterionEntry[]
}
export interface ParticipationCategory {
  code: string
  label: string
  rows: ParticipationCriterionRow[]
}
export interface ParticipationGuide {
  rewriteStatus?: 'PENDING' | 'READY' | 'PARTIAL' | 'UNAVAILABLE'
  categories?: ParticipationCategory[]
  conditions: ParticipationCondition[]
  rules?: ParticipationRule[]
  variants?: { name: string; description: string }[]
}

export type BusinessTypeCode = 'RND' | 'DEMONSTRATION' | 'COMMERCIALIZATION' | 'ADOPTION'
  | 'CERTIFICATION' | 'MARKET' | 'FINANCE' | 'WORKFORCE' | 'ADVISORY' | 'SPACE'
  | 'EXPORT' | 'INVESTMENT' | 'EDUCATION' | 'SURVEY' | 'IP' | 'STARTUP' | 'TRANSFER' | 'SAFETY'
  | 'COST_RELIEF' | 'QUALIFICATION' | 'WORK_EXPERIENCE' | 'DATA' | 'INTERNATIONAL' | 'NETWORKING' | 'COMPREHENSIVE'

export type NoticeNatureCode = 'RESULT' | 'REGULATION' | 'AWARD' | 'DESIGNATION_RECRUITMENT' | 'GENERAL' | 'CONTEST'
  | 'DEMAND_SURVEY' | 'ADMINISTRATIVE' | 'BRIEFING' | 'SUPPORT' | 'OPERATOR' | 'PROCUREMENT'

export interface BusinessTypeSummary {
  noticeNature?: { code: NoticeNatureCode; label: string } | null
  status: 'CLASSIFIED' | 'REVIEW_REQUIRED' | 'NOT_APPLICABLE'
  code: BusinessTypeCode | null
  label: string | null
  description: string | null
  explanation: string
  details: string[]
  sources: NonNullable<ProposalPreparationItem['source']>[]
}

export interface DocumentDetail {
  analysisStatus: DocumentAnalysisStatus
  analysisAction?: AnalysisAction | null
  analysisFailureReason: string | null
  detectionId: number
  analysisPending: boolean
  organizationName: string
  boardName: string
  title: string
  publishedAt: string | null
  changeType: ChangeType
  originalUrl: string
  lastCheckedAt: string
  analysis: DocumentAnalysis | null
  attachments: DocumentAttachment[]
  businessType?: BusinessTypeSummary | null
  responsibleOrganizations?: ResponsibleOrganization[]
  participationGuide?: ParticipationGuide
  submissionGuide?: SubmissionGuide
}

export interface SimilarNoticeComparisonSide {
  organizationName: string
  purpose: string
  supportScale: string
  applicationDeadline: string
  eligibility: string
  requiredPartner: string
}

export interface SimilarNoticeResult {
  currentNotice: SimilarNoticeComparisonSide
  similarNotices: Array<{
    detectionId: number
    similarityScore: number | null
    matchBasis?: 'HYBRID' | 'LEXICAL' | 'SEMANTIC' | 'LEXICAL_ONLY'
    title: string
    originalUrl: string
    comparison: SimilarNoticeComparisonSide
    legalReview?: {
      overallStatus: 'HIGH' | 'REVIEW_REQUIRED' | 'RESTRICTION_FOUND' | 'DATA_INSUFFICIENT' | 'ASSESSMENT_INCOMPLETE' | 'NOT_FOUND'
      summary: string
      checks: Array<{
        type: 'DUPLICATE_SUPPORT' | 'COST_DOUBLE_COUNTING' | 'RESULT_IP_REUSE' | 'CONFIDENTIALITY' | 'PROPOSAL_TEXT_REUSE'
        label: string
        status: 'HIGH' | 'REVIEW_REQUIRED' | 'RESTRICTION_FOUND' | 'DATA_INSUFFICIENT' | 'ASSESSMENT_INCOMPLETE' | 'NOT_FOUND'
        finding: string
        evidence: string
      }>
      disclaimer: string
    }
  }>
}

export interface LegalPairResult {
  usesDemoProfile?: boolean
  status: 'COMPLETED' | 'UNAVAILABLE' | 'NEEDS_EVIDENCE'
  message: string
  insights: Array<{
    type: string
    comparison: string
    implication: string
    verification: string
    evidenceIds: number[]
  }>
}

export interface ProposalTemplateInspection {
  status: 'WRITABLE' | 'NOT_WRITABLE' | 'UNAVAILABLE'
  sectionTitles: string[]
  message: string
}

export interface ProposalSource {
  relatedFileNames?: string[]
  attachmentId: number
  partIndex: number
  fileName: string
  attachmentName: string
  available: boolean
  reason: string
}

export interface ProposalWrittenDraft {
  status: 'COMPLETED' | 'NEEDS_TEMPLATE' | 'UNAVAILABLE'
  fileName: string
  usesDemoProfile: boolean
  message: string
  sections: Array<{
    title: string
    body: string
    sourceQuote: string
    selectionReason: string
    companyEvidence: string[]
    confirmationItems: string[]
  }>
}

export interface ProposalDraftState {
  drafts: SavedProposalDraft[]
  running: Array<{ attachmentId: number; partIndex: number; operationId: string | null; kind: 'GENERATE' | 'REGENERATE' | 'RESTORE' }>
}

export interface SavedProposalDraft {
  attachmentId: number
  partIndex: number
  attachmentName: string
  createdAt: string
  lastViewedAt: string
  result: ProposalWrittenDraft
  revision: number
  canRestorePrevious: boolean
  lastOperationId: string | null
}

export interface TelegramRecipient { chatId: string; name: string; enabled: boolean }
export interface TelegramSettings {
  version: number | null
  enabled: boolean
  botConfigured: boolean
  recipients: TelegramRecipient[]
  updatedAt: string | null
}
export type TelegramSettingsPayload = Pick<TelegramSettings, 'version' | 'enabled' | 'recipients'>
export interface TelegramConnection {
  botConnected: boolean; chatConnected: boolean
  botName: string | null; botUsername: string | null
  chatTitle: string | null; chatType: string | null
  message: string; checkedAt: string
}
export type TelegramDeliveryStatus = 'SENT' | 'PARTIAL' | 'FAILED' | 'SENDING' | 'NOT_SENT' | 'PREPARING' | 'REPORT_FAILED'
export interface TelegramReport {
  reportId: number; runId: number; title: string | null
  triggerType: 'MANUAL' | 'SCHEDULED'
  createdAt: string; generatedAt: string | null
  status: TelegramDeliveryStatus
  recipientCount: number; sentCount: number; failedCount: number
  errorMessage: string | null
}
export interface TelegramRecipientDelivery {
  deliveryId: number; chatId: string; name: string | null
  status: 'PENDING' | 'SENT' | 'FAILED'
  attemptCount: number; attemptedAt: string | null; sentAt: string | null
  errorMessage: string | null
}
export interface TelegramReportDetail {
  report: TelegramReport
  body: string | null
  deliveries: TelegramRecipientDelivery[]
}


export interface EmailRecipient { address: string; name: string; enabled: boolean }
export interface EmailSettings {
  version: number | null; enabled: boolean; configured: boolean
  provider: 'GMAIL' | 'NAVER'; senderAddress: string; senderName: string
  recipients: EmailRecipient[]; updatedAt: string | null
}
export type EmailSettingsPayload = Pick<EmailSettings, 'version' | 'enabled' | 'recipients'>
export type EmailRecipientDelivery = Omit<TelegramRecipientDelivery, 'chatId'> & { address: string }
export type DeliveryChannel = 'ALL' | 'TELEGRAM' | 'EMAIL'
export type ChannelDeliverySummary = Pick<TelegramReport, 'status' | 'recipientCount' | 'sentCount' | 'failedCount' | 'errorMessage'>
export interface ReportDelivery {
  reportId: number; runId: number; title: string | null; createdAt: string; generatedAt: string | null
  telegram: ChannelDeliverySummary; email: ChannelDeliverySummary
}
export interface ReportDeliveryDetail {
  report: ReportDelivery; body: string | null; emailPreviewHtml?: string | null
  telegramDeliveries: TelegramRecipientDelivery[]; emailDeliveries: EmailRecipientDelivery[]
}

export interface MonitoringRunActivity {
  running: boolean
  runId: number | null
  status: RunStatus | null
}
