// 서버 API 호출. 가상 계정은 X-Demo-User 헤더, 방문자 세션은 쿠키로 구분한다.

export type Role = 'student' | 'professor' | 'admin'

export interface Account {
  id: number
  role: Role
  name: string
  student_no: string | null
  department: string | null
  grade: number | null
  max_credits: number | null
  note: string | null
}

export interface SessionInfo {
  site_title: string
  recruit_semester: string
  target_semester: string
  today: string
  accounts: Account[]
  default_user_id: number
  departments: { id: number; name: string; kind: string }[]
  notices: string[]
  ai_models?: { llm: string; embed: string; slow?: boolean } // 표현 검토·초안 모델 / 의미 검색 모델 / 생각이 긴 모델(학교 AX)
  message?: string
  auto_reset?: boolean // 오래 쉬었다 돌아와서 서버가 시연 데이터를 처음 상태로 되돌렸음
}

export interface Funding {
  id: number
  title: string
  kind: '신설' | '재개설' | '비교과'
  form: '정규' | '비교과'
  category: string | null
  department: string | null
  grades: string
  goals: string
  keywords: string[]
  count: number
  goal: number
  deadline: string | null
  d_day: number | null
  status: 'recruiting' | 'reached' | 'closed'
  status_label: string
  proposer_role: string
  applied: boolean
  is_owner: boolean
  can_apply: boolean
  can_cancel: boolean
  can_revise?: boolean // 내가 연 펀딩이고 모집 중이면 설명·계획서를 고칠 수 있다 [결정 12.11]
  applied_at?: string
}

export interface DistRow {
  label: string
  count: number | null // null: 3명 미만이라 숫자를 가린 '기타'
  percent: number | null
}

/** 분포 한 칸을 글로. 숫자를 가린 칸은 '기타 3명 미만' */
export const distLabel = (d: DistRow, withCount = true) =>
  d.count === null || d.percent === null
    ? `${d.label} 3명 미만`
    : withCount
      ? `${d.label} ${d.count}명(${d.percent}%)`
      : `${d.label} ${d.percent}%`

export interface FundingDetail extends Funding {
  description: string
  professors: { name: string; field: string }[]
  review_department: string
  recruit_semester: string
  target_semester: string
  start_date: string | null
  distribution: { hidden: boolean; notice: string; by_department: DistRow[]; by_grade: DistRow[] }
  syllabus: {
    version: number
    format: string
    unit: string
    items: { no: number; topic: string }[]
    source: string
    note: string | null
    changes: PlanChange[]
    disclaimer: string
  } | null
  history: { semester: string; title: string; count: number; goal: number; result: string; departments: string[] }[]
  notices: string[]
  revised_at?: string | null // 개설자가 설명·계획서를 고친 시각
}

/** 개설자 수정: AI가 고쳐 본 안 (저장되지 않은 제안) */
export interface RevisionDraft {
  description: string
  plan: { no: number; topic: string }[]
  changed: string[] // 실제로 바뀐 곳 (서버가 비교한 결과): '설명', '11주' …
  source: 'ai' | 'none'
  notice: string | null
  ms: number
}

export interface CourseHit {
  type: 'course'
  score: number
  matched: string[]
  course_id: number
  code: string
  name: string
  department: string
  category: string
  grade: number
  credits: number
  goals: string
  keywords: string[]
  section: string
  professor: string | null
  schedule: string
  capacity: number
}

export type FundingHit = Funding & { type: 'funding'; score: number; matched: string[] }
export type SearchHit = CourseHit | FundingHit

export interface SearchResult {
  query: string
  mode: 'semantic' | 'keyword'
  notice: string | null
  expanded: { word: string; adds: string }[] // 같은 말 묶음으로 덧붙여 찾은 말
  threshold: number
  ms: number
  total: number
  no_match: boolean
  items: SearchHit[]
}

export interface TopicCount {
  topic: string
  count: number
}

export interface PlanChange {
  label: string
  before: string
  after: string
  basis: string
  topic: string
}

export interface ReviewItem {
  funding_id: number
  title: string
  kind: string
  form: string
  kind_label: string
  proposer_role: string
  count: number
  goal: number
  status_label: string
  departments: string
  grades: string
  conditions: string
  review_department: string
  review_department_id: number
  basis: string
  topics: TopicCount[]
  professors: string
  plan_status: string | null
  plan_changes: PlanChange[]
  registered_at: string
  open_result: string | null
  was_cancelled: boolean | null
  converted_count: number | null
}

export interface ReviewBoard {
  total: number
  items: ReviewItem[]
  departments: { id: number; name: string; count: number }[]
  review_notice: string
  result_guide: string
  result_notice: string
}

export interface PlanInfo {
  status: string | null
  unit: string
  format: string
  base_items: { no: number; topic: string }[]
  items: { no: number; topic: string }[]
  changes: PlanChange[]
  method: string | null
  updated_at: string | null
  topics: TopicCount[]
  hidden_topics: number
  topic_source: string | null
  message_count: number
  sender_count: number
  disclaimer: string
}

export type AdminFunding = FundingDetail & { plan: PlanInfo }

export interface Finding {
  category: string
  start: number
  end: number
  text: string
}

export interface SanctionState {
  violations: number
  restricted: boolean
  remaining_seconds: number
  restricted_until: string | null
  needs_admin: boolean
  notice?: string
}

export interface Advisory {
  type: string
  reason: string
  suggestion: string
}

/** 서버가 글을 막았을 때 함께 주는 정보 (걸린 부분, 제재 상태, 대기 시간) */
export interface BlockDetail {
  message: string
  category?: string
  findings?: Finding[]
  sanction?: SanctionState
  log_id?: number
  spam?: boolean
  wait_seconds?: number
  restricted?: boolean
}

export interface DraftInput {
  keywords: string[]
  form: '정규' | '비교과'
  category: string | null
  department_id: number | null
  grade_min: number
  grade_max: number
}

export interface Draft {
  title: string
  description: string
  goals: string
  plan: { no: number; topic: string }[]
  source: 'ai' | 'template'
  notice: string | null
  ms: number
  format: string
}

export interface Professor {
  id: number
  name: string
  department: string | null
  field: string | null
  score: number | null
  recommended: boolean
}

export interface MessageItem {
  id: number
  funding_id: number
  funding_title: string
  body: string
  created_at: string
  reported?: boolean
}

export type MyFunding = Funding & {
  distribution: FundingDetail['distribution']
  message_count: number
  topics: TopicCount[]
}

/** 가상 계정 한 명 (신고된 메시지의 발신자·개설자 확인용) */
export interface PersonInfo {
  student_no: string | null
  name: string
  department: string | null
  grade: number | null
  role: string | null
}

export interface ModerationBoard {
  reports: {
    id: number
    status: string
    reason: string | null
    body: string
    funding_title: string
    sender_info: PersonInfo
    receiver_info: PersonInfo
    ai_flag: boolean
    created_at: string
    handled_at: string | null
    sender_state: SanctionState
  }[]
  blocked: {
    id: number
    category: string
    target: string
    body: string
    matched: string[]
    sender: string
    counted: boolean
    fp_status: string | null
    created_at: string
  }[]
  sanctions: ({ id: number; sender: string } & SanctionState)[]
  rules: { warn_limit: number; admin_limit: number; short_minutes: number; long_minutes: number }
}

export interface DictWord {
  id: number
  word: string
  extra: string | null
}

export interface AdminSettings {
  goal_regular: number
  goal_extra: number
  similarity_threshold: number
  group_threshold: number
  recruit_deadline: string
  dictionary: { banned: DictWord[]; allow: DictWord[]; topic: DictWord[]; synonym: DictWord[] }
  departments: { id: number; name: string; kind: string }[]
  ai_usage: Record<string, number>
  notes: Record<string, string>
  message?: string
}

/** 같은 수요 묶음: 학습 목표가 비슷한 펀딩을 묶어 중복 제외 합계를 낸 것 [기획서 ① ②] */
export interface DemandGroup {
  no: number
  members: {
    funding_id: number
    title: string
    kind_label: string
    proposer_role: string
    count: number
    goal: number
    status_label: string
    review_department: string
  }[]
  total: number
  summed: number
  overlap: number
  goal: number
  reached: boolean
  any_member_reached: boolean
  similarity: number | null
  same_course: boolean
}
export interface DemandGroups {
  threshold: number
  groups: DemandGroup[]
  total: number
  not_compared: number
  notice: string
}

/** 조회 메뉴의 개설강좌 한 줄 (실제 사이트 표와 같은 열) [스크린샷 01] */
export interface LookupCourse {
  offering_id: number
  course_id: number
  code: string
  name: string
  department: string
  category: string
  category_short: string
  grade: number
  credits: number
  theory_practice: string
  section: string
  professor: string | null
  schedule: string
  period: string
  class_type: string
  note: string
  capacity: number
}

let currentUserId: number | null = null
export function setApiUser(id: number | null) {
  currentUserId = id
}

export class ApiError extends Error {
  status: number
  detail: BlockDetail | null
  constructor(status: number, message: string, detail: BlockDetail | null = null) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (currentUserId != null) headers['X-Demo-User'] = String(currentUserId)
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(url, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, '서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.')
  }
  if (!res.ok) {
    let message = `요청을 처리하지 못했습니다. (${res.status})`
    let detail: BlockDetail | null = null
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') message = data.detail
      else if (Array.isArray(data.detail)) message = '입력한 내용을 다시 확인해 주세요. (글자 수나 빠진 항목)'
      else if (data.detail && typeof data.detail.message === 'string') {
        detail = data.detail as BlockDetail
        message = detail.message
      }
    } catch {
      /* 본문이 JSON이 아니면 기본 문구 */
    }
    throw new ApiError(res.status, message, detail)
  }
  return res.json() as Promise<T>
}

const qs = (params: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export type FundingInput = DraftInput & {
  title: string
  description: string
  goals: string
  plan: { topic: string }[]
  professor_ids: number[]
  plan_source: string
  confirm: boolean
}

export const api = {
  session: () => request<SessionInfo>('GET', '/api/demo/session'),
  reset: () => request<SessionInfo>('POST', '/api/demo/reset'),
  fundings: (f: { department_id?: number | null; grade?: number | null; kind?: string | null }) =>
    request<{ total: number; items: Funding[] }>('GET', `/api/fundings${qs(f)}`),
  funding: (id: number) => request<FundingDetail>('GET', `/api/fundings/${id}`),
  apply: (id: number) =>
    request<{ message: string; reached_now: boolean; funding: FundingDetail }>('POST', `/api/fundings/${id}/applications`, { intend: true }),
  cancel: (id: number) =>
    request<{ message: string; reverted: boolean; funding: FundingDetail }>('DELETE', `/api/fundings/${id}/applications/me`),
  myApplications: () => request<{ total: number; items: Funding[] }>('GET', '/api/me/applications'),
  search: (q: string) => request<SearchResult>('GET', `/api/search${qs({ q })}`),

  // 조회 메뉴: 개설강좌 (학과 · 학년 · 이수구분)
  lookupCourses: (f: { department_id?: number | null; grade?: number | null; category?: string; scope?: 'all' | 'liberal' }) =>
    request<{ total: number; items: LookupCourse[]; categories: string[]; semester: string }>('GET', `/api/lookup/courses${qs(f)}`),

  // 새 펀딩 개설 · 교수 주제 등록
  draft: (input: DraftInput) => request<Draft>('POST', '/api/drafts', input),
  professors: (q: string) => request<{ mode: string; items: Professor[] }>('GET', `/api/professors${qs({ q })}`),
  checkText: (text: string) => request<{ ok: boolean; findings: Finding[] }>('POST', '/api/moderation/check', { text }),
  createFunding: (input: FundingInput) =>
    request<{ status: 'created' | 'advisory'; message?: string; funding?: FundingDetail; advisory?: Advisory; ai_checked?: boolean }>(
      'POST',
      '/api/fundings',
      input,
    ),
  myFundings: () => request<{ total: number; items: MyFunding[] }>('GET', '/api/me/fundings'),
  // 개설자 수정: AI 제안(저장 안 함) → 개설자가 확인한 내용만 반영
  reviseDraft: (id: number, instruction: string) => request<RevisionDraft>('POST', `/api/fundings/${id}/revision-draft`, { instruction }),
  reviseFunding: (id: number, input: { description: string; plan: { topic: string }[]; confirm: boolean }) =>
    request<{ status: 'saved' | 'advisory'; message?: string; funding?: FundingDetail; advisory?: Advisory }>('PATCH', `/api/fundings/${id}`, input),
  myNominations: () => request<{ total: number; items: MyFunding[] }>('GET', '/api/me/nominations'),

  // 익명 의견 메시지
  sendMessage: (fundingId: number, body: string, confirm: boolean) =>
    request<{ status: 'sent' | 'advisory'; message?: string; advisory?: Advisory; ai_checked?: boolean }>(
      'POST',
      `/api/fundings/${fundingId}/messages`,
      { body, confirm },
    ),
  myMessages: () =>
    request<{ sent: MessageItem[]; received: MessageItem[]; report_reasons: string[]; sanction: SanctionState }>(
      'GET',
      '/api/me/messages',
    ),
  reportMessage: (id: number, reason: string) => request<{ message: string }>('POST', `/api/messages/${id}/report`, { reason }),
  myModeration: () => request<SanctionState>('GET', '/api/me/moderation'),
  reportFalsePositive: (logId: number) =>
    request<{ message: string }>('POST', `/api/moderation/logs/${logId}/false-positive`),

  // 관리자
  reviewItems: (f: { department_id?: number | null; kind?: string | null } = {}) =>
    request<ReviewBoard>('GET', `/api/admin/review-items${qs(f)}`),
  adminFunding: (id: number) => request<AdminFunding>('GET', `/api/admin/fundings/${id}`),
  demandGroups: () => request<DemandGroups>('GET', '/api/admin/demand-groups'),
  rerunPlan: (id: number) => request<PlanInfo>('POST', `/api/admin/fundings/${id}/plan-update`),
  exportPreview: (departmentId?: number | null) =>
    request<{ headers: string[]; rows: (string | number)[][]; total: number; applicant_total?: number; applicant_headers?: string[] }>(
      'GET',
      `/api/admin/export/preview${qs({ department_id: departmentId })}`,
    ),
  exportUrl: (departmentId?: number | null) => `/api/admin/export.xlsx${qs({ department_id: departmentId })}`,
  moderationBoard: () => request<ModerationBoard>('GET', '/api/admin/moderation'),
  reportAction: (id: number, action: 'restrict' | 'dismiss', minutes = 60) =>
    request<{ message: string }>('POST', `/api/admin/reports/${id}/action`, { action, minutes }),
  sanctionAction: (id: number, action: 'release' | 'extend', minutes = 60) =>
    request<{ message: string }>('POST', `/api/admin/sanctions/${id}/action`, { action, minutes }),
  falsePositiveAction: (logId: number, accept: boolean, word?: string) =>
    request<{ message: string }>('POST', `/api/admin/moderation/logs/${logId}/false-positive`, { accept, word }),
  settings: () => request<AdminSettings>('GET', '/api/admin/settings'),
  saveSettings: (s: {
    goal_regular: number
    goal_extra: number
    similarity_threshold: number
    group_threshold: number
    recruit_deadline: string
  }) =>
    request<AdminSettings>('PUT', '/api/admin/settings', s),
  addWord: (kind: string, word: string, extra?: string) =>
    request<AdminSettings>('POST', '/api/admin/dictionary', { kind, word, extra }),
  deleteWord: (id: number) => request<AdminSettings>('DELETE', `/api/admin/dictionary/${id}`),

  /** 엑셀 내려받기: 가상 계정 헤더가 필요해서 fetch 로 받아 저장한다 */
  downloadExcel: (departmentId?: number | null): Promise<string> => saveExcel(api.exportUrl(departmentId), '강의펀딩_검토자료.xlsx'),
  /** 신고 처리 내역 엑셀 (신고된 원문 · 발신자 · 받은 개설자 · 처리 결과) */
  downloadReportsExcel: (): Promise<string> => saveExcel('/api/admin/reports.xlsx', '강의펀딩_신고처리내역.xlsx'),
}

async function saveExcel(path: string, fallbackName: string): Promise<string> {
  const headers: Record<string, string> = {}
  if (currentUserId != null) headers['X-Demo-User'] = String(currentUserId)
  const res = await fetch(path, { headers, credentials: 'same-origin' })
  if (!res.ok) throw new ApiError(res.status, '엑셀을 만들지 못했습니다.')
  const disposition = res.headers.get('content-disposition') ?? ''
  const match = /filename\*=UTF-8''([^;]+)/.exec(disposition)
  const name = match ? decodeURIComponent(match[1]) : fallbackName
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
  return name
}
