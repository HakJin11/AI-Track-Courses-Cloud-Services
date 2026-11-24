import { useEffect, useState } from 'react'
import { api, type LookupCourse } from '../../api'
import { Notice, SectionTitle, Tabs } from '../../components/ui'
import { useSession } from '../../session'

// 조회 메뉴: 실제 수강신청 사이트의 '개설강좌' 화면과 같은 배치 [스크린샷 01] [결정]
// 탭 → 회색 필터(학과 · 학년 · 이수구분) → 왼쪽 과목 목록 + 오른쪽 상세 표. 데이터는 전부 가상.
const TABS = [
  { key: 'open', label: '개설강좌' },
  { key: 'liberal', label: '센텀캠퍼스(교양)' },
  { key: 'required', label: '미이수필수과목' },
  { key: 'history', label: '수강신청 내역조회' },
] as const
type TabKey = (typeof TABS)[number]['key']

const DETAIL_HEADS = ['교과목번호', '분반', '교과목명', '이수구분', '학점', '이론/실습', '담당교수', '강의시간', '강의기간', '수업유형', '비고', '가능인원']

export function LookupPage() {
  const [tab, setTab] = useState<TabKey>('open')
  return (
    <div>
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === 'open' && <CourseLookup key="open" scope="all" />}
      {tab === 'liberal' && <CourseLookup key="liberal" scope="liberal" />}
      {tab === 'required' && (
        <EmptyTable
          title="미이수 필수과목"
          heads={['교과목번호', '교과목명', '이수구분', '학년', '학점']}
          message="조회된 미이수 필수과목이 없습니다."
          note="※ 시연용 가상 계정에는 이수 내역이 없어 표시할 과목이 없습니다."
        />
      )}
      {tab === 'history' && (
        <EmptyTable
          title="수강신청 내역"
          heads={DETAIL_HEADS.slice(0, 8)}
          message="수강신청 내역이 없습니다."
          note="※ 지금은 수강신청 기간이 아닙니다. 강의 펀딩 신청 내역은 '강의 펀딩 시스템 → 내 신청 내역'에서 확인합니다."
        />
      )}
    </div>
  )
}

function CourseLookup({ scope }: { scope: 'all' | 'liberal' }) {
  const { info, user } = useSession()
  const majors = info.departments.filter((d) => d.kind === 'major')
  const mine = majors.find((d) => d.name === user.department)
  // 실제 사이트처럼 내 학과 · 내 학년으로 시작한다 (교수 · 관리자 계정은 전체)
  const [departmentId, setDepartmentId] = useState<number | ''>(scope === 'all' && mine ? mine.id : '')
  const [grade, setGrade] = useState<number | ''>(scope === 'all' && user.grade ? user.grade : '')
  const [category, setCategory] = useState('')
  const [items, setItems] = useState<LookupCourse[] | null>(null)
  const [categories, setCategories] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<number | null>(null)

  useEffect(() => {
    let alive = true
    api
      .lookupCourses({ department_id: departmentId || null, grade: grade || null, category, scope })
      .then((res) => {
        if (!alive) return
        setItems(res.items)
        setCategories(res.categories)
        setError(null)
        setSelected((prev) => (res.items.some((i) => i.course_id === prev) ? prev : (res.items[0]?.course_id ?? null)))
      })
      .catch((e: Error) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [departmentId, grade, category, scope])

  // 왼쪽은 과목(이름) 목록, 오른쪽은 고른 과목의 분반. 좁은 화면에서는 왼쪽 목록을 숨기고 전부 보여 준다.
  const names = items ? [...new Map(items.map((i) => [i.course_id, i])).values()] : []
  const picked = items?.filter((i) => i.course_id === selected) ?? []

  return (
    <>
      <div className="dsu-filter">
        {scope === 'all' && (
          <label>
            학과
            <select
              className="dsu-input w-[170px]"
              value={departmentId}
              onChange={(e) => setDepartmentId(e.target.value ? Number(e.target.value) : '')}
            >
              <option value="">전체</option>
              {majors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {scope === 'all' && (
          <label>
            학년
            <select className="dsu-input w-[80px]" value={grade} onChange={(e) => setGrade(e.target.value ? Number(e.target.value) : '')}>
              <option value="">전체</option>
              {[1, 2, 3, 4].map((g) => (
                <option key={g} value={g}>
                  {g}학년
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          이수구분
          <select className="dsu-input w-[100px]" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">전체</option>
            {categories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="mt-[6px] text-right text-[12px] text-[#888]">
        {info.site_title.replace(' 수강신청', '')} 개설 목록 · 가상 데이터 · 교양은 학과·학년 공통
      </p>

      {error ? (
        <Notice className="mt-[11px]">{error}</Notice>
      ) : (
        <div className="grid grid-cols-1 gap-x-[16px] lg:grid-cols-[198px_1fr]">
          <div className="hidden lg:block">
            <SectionTitle total={names.length}>개설과목</SectionTitle>
            <div className="dsu-table-wrap">
              <table className="dsu-table">
                <thead>
                  <tr>
                    <th>교과목명</th>
                  </tr>
                </thead>
                <tbody>
                  {names.map((c) => (
                    <tr
                      key={c.course_id}
                      className={`clickable ${selected === c.course_id ? 'selected' : ''}`}
                      onClick={() => setSelected(c.course_id)}
                    >
                      <td className="left">{c.name}</td>
                    </tr>
                  ))}
                  {items && names.length === 0 && (
                    <tr>
                      <td className="text-[#888]">조회된 과목이 없습니다.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
          <div className="min-w-0">
            {/* 넓은 화면: 고른 과목만 / 좁은 화면: 조건에 맞는 과목 전부 */}
            <div className="max-lg:hidden">
              <DetailTable rows={picked} loaded={items !== null} />
            </div>
            <div className="lg:hidden">
              <DetailTable rows={items ?? []} loaded={items !== null} />
            </div>
          </div>
        </div>
      )}
    </>
  )
}

function DetailTable({ rows, loaded }: { rows: LookupCourse[]; loaded: boolean }) {
  return (
    <>
      <SectionTitle total={rows.length}>개설과목 상세조회</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[860px]">
          <thead>
            <tr>
              {DETAIL_HEADS.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.offering_id}>
                <td>
                  <span className="dsu-badge">{r.code}</span>
                </td>
                <td>{r.section}</td>
                <td className="left whitespace-nowrap">{r.name}</td>
                <td title={r.category}>{r.category_short}</td>
                <td>{r.credits.toFixed(1)}</td>
                <td className="whitespace-nowrap">{r.theory_practice}</td>
                <td className="whitespace-nowrap">{r.professor ?? '-'}</td>
                <td className="left whitespace-nowrap">{r.schedule}</td>
                <td>{r.period}</td>
                <td className="whitespace-nowrap">{r.class_type}</td>
                <td>{r.note}</td>
                <td>{r.capacity}</td>
              </tr>
            ))}
            {loaded && rows.length === 0 && (
              <tr>
                <td colSpan={DETAIL_HEADS.length} className="!h-[60px] text-[#888]">
                  조회된 개설강좌가 없습니다. 학과 · 학년 · 이수구분을 바꿔 보세요.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  )
}

function EmptyTable({ title, heads, message, note }: { title: string; heads: string[]; message: string; note: string }) {
  return (
    <>
      <SectionTitle total={0}>{title}</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table sm:min-w-[640px]">
          <thead>
            <tr>
              {heads.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <td colSpan={heads.length} className="!h-[60px] text-[#888]">
                {message}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mt-[8px] text-[13px] text-[#888]">{note}</p>
    </>
  )
}
