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
  applied_at?: string
}

export interface DistRow {
  label: string
  count: number
  percent: number
}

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
    disclaimer: string
  } | null
  history: { semester: string; title: string; count: number; goal: number; result: string; departments: string[] }[]
  notices: string[]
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
  threshold: number
  ms: number
  total: number
  no_match: boolean
  items: SearchHit[]
}

export interface ReviewItem {
  funding_id: number
  title: string
  kind: string
  form: string
  count: number
  goal: number
  review_department: string
  registered_at: string
}

let currentUserId: number | null = null
export function setApiUser(id: number | null) {
  currentUserId = id
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, url: string): Promise<T> {
  const headers: Record<string, string> = {}
  if (currentUserId != null) headers['X-Demo-User'] = String(currentUserId)
  let res: Response
  try {
    res = await fetch(url, { method, headers, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, '서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.')
  }
  if (!res.ok) {
    let message = `요청을 처리하지 못했습니다. (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      /* 본문이 JSON이 아니면 기본 문구 */
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

const qs = (params: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const api = {
  session: () => request<SessionInfo>('GET', '/api/demo/session'),
  reset: () => request<SessionInfo>('POST', '/api/demo/reset'),
  fundings: (f: { department_id?: number | null; grade?: number | null; kind?: string | null }) =>
    request<{ total: number; items: Funding[] }>('GET', `/api/fundings${qs(f)}`),
  funding: (id: number) => request<FundingDetail>('GET', `/api/fundings/${id}`),
  apply: (id: number) =>
    request<{ message: string; reached_now: boolean; funding: FundingDetail }>('POST', `/api/fundings/${id}/applications`),
  cancel: (id: number) =>
    request<{ message: string; reverted: boolean; funding: FundingDetail }>('DELETE', `/api/fundings/${id}/applications/me`),
  myApplications: () => request<{ total: number; items: Funding[] }>('GET', '/api/me/applications'),
  search: (q: string) => request<SearchResult>('GET', `/api/search${qs({ q })}`),
  reviewItems: () => request<{ total: number; items: ReviewItem[] }>('GET', '/api/admin/review-items'),
}
