import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Funding, type ReviewItem } from '../../api'
import { CountText, DDay, formLabel, KindText, Notice, SectionTitle, StatusText, Tabs } from '../../components/ui'
import { useSession } from '../../session'
import { FindTab } from './FindTab'

const STUDENT_TABS = [
  { key: 'find', label: '펀딩 찾기' },
  { key: 'new', label: '새 펀딩' },
  { key: 'mine', label: '내 신청 내역' },
  { key: 'notice', label: '유의 사항' },
] as const
const PROFESSOR_TABS = [
  { key: 'find', label: '펀딩 찾기' },
  { key: 'new', label: '주제 등록' },
  { key: 'notice', label: '유의 사항' },
] as const
const ADMIN_TABS = [
  { key: 'review', label: '학기말 검토 목록' },
  { key: 'find', label: '펀딩 현황' },
] as const

type TabKey = 'find' | 'new' | 'mine' | 'notice' | 'review'

/** 강의 펀딩 시스템: 수강신청 사이트 안의 메뉴 하나. 학생·교수·관리자 계정에 따라 탭이 달라진다. */
export function FundingPage() {
  const { user } = useSession()
  const [params, setParams] = useSearchParams()
  const tabs = user.role === 'admin' ? ADMIN_TABS : user.role === 'professor' ? PROFESSOR_TABS : STUDENT_TABS
  const requested = params.get('tab') as TabKey | null
  const tab: TabKey = tabs.some((t) => t.key === requested) ? requested! : tabs[0].key
  const go = (key: TabKey) => setParams(key === tabs[0].key ? {} : { tab: key })

  return (
    <div>
      <Tabs tabs={tabs} value={tab} onChange={go} />
      {tab === 'find' && (
        <FindTab
          newLabel={user.role === 'student' ? '새 펀딩' : user.role === 'professor' ? '주제 등록' : null}
          onNewFunding={() => go('new')}
        />
      )}
      {tab === 'new' && <ComingSoon role={user.role} />}
      {tab === 'mine' && <MyApplications />}
      {tab === 'notice' && <NoticeTab />}
      {tab === 'review' && <ReviewList />}
    </div>
  )
}

function ComingSoon({ role }: { role: string }) {
  return (
    <Notice className="mt-[11px]">
      {role === 'professor' ? '교수 주제 등록' : '새 펀딩 개설'} 화면은 준비 중입니다.
      <br />
      키워드 · 희망 형태 · 권장 학년 · 이수구분을 입력하면 AI가 제목 · 설명 · 계획서 초안을 만들고, 비슷한 개설 강의와 펀딩을
      먼저 보여 줄 예정입니다.
    </Notice>
  )
}

function MyApplications() {
  const { version, bump } = useSession()
  const [items, setItems] = useState<Funding[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    api
      .myApplications()
      .then((res) => alive && setItems(res.items))
      .catch((e: Error) => alive && setMessage(e.message))
    return () => {
      alive = false
    }
  }, [version])

  const cancel = async (f: Funding) => {
    if (!window.confirm(`'${f.title}' 신청을 취소할까요?`)) return
    setBusy(true)
    try {
      const res = await api.cancel(f.id)
      setMessage(res.message)
    } catch (e) {
      setMessage((e as Error).message)
    } finally {
      setBusy(false)
      bump()
    }
  }

  return (
    <div>
      <SectionTitle total={items?.length ?? 0}>내 신청 내역</SectionTitle>
      {message && (
        <p role="status" className="m-0 mb-[8px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[8px] font-bold text-[#1d5f9f]">
          {message}
        </p>
      )}
      {items && items.length === 0 ? (
        <Notice>
          신청한 펀딩이 없습니다.
          <br />※ '펀딩 찾기' 탭에서 원하는 수업을 검색해 신청해 보세요.
        </Notice>
      ) : (
        <div className="dsu-table-wrap">
          <table className="dsu-table min-w-[720px]">
            <thead>
              <tr>
                <th>형태</th>
                <th>펀딩명</th>
                <th>희망 형태</th>
                <th>신청 인원 / 목표</th>
                <th>마감</th>
                <th>상태</th>
                <th>신청 일시</th>
                <th>취소</th>
              </tr>
            </thead>
            <tbody>
              {items?.map((f) => (
                <tr key={f.id}>
                  <td>
                    <KindText kind={f.kind} />
                  </td>
                  <td className="left">{f.title}</td>
                  <td>{formLabel(f)}</td>
                  <td>
                    <CountText f={f} />
                  </td>
                  <td>
                    <DDay f={f} />
                  </td>
                  <td>
                    <StatusText f={f} />
                  </td>
                  <td>{f.applied_at?.replace('T', ' ')}</td>
                  <td>
                    <button type="button" className="dsu-btn line" disabled={busy || !f.can_cancel} onClick={() => cancel(f)}>
                      신청 취소
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="m-0 mt-[7px] text-[12px] text-[#777]">※ 신청 취소는 모집이 끝나기 전까지만 할 수 있습니다. 취소하면 인원이 바로 다시 집계됩니다.</p>
    </div>
  )
}

function NoticeTab() {
  const { info } = useSession()
  return (
    <div>
      <SectionTitle>강의 펀딩 유의 사항</SectionTitle>
      <Notice>
        {info.notices.map((n) => (
          <span key={n} className="block">
            ※ {n}
          </span>
        ))}
      </Notice>
      <SectionTitle>이용 순서</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table">
          <thead>
            <tr>
              <th className="w-[70px]">순서</th>
              <th>할 일</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>1</td>
              <td className="left">'펀딩 찾기'에서 듣고 싶은 수업을 키워드로 검색합니다. 개설 강의와 비슷한 펀딩이 함께 나옵니다.</td>
            </tr>
            <tr>
              <td>2</td>
              <td className="left">학습 목표를 비교합니다. 맞는 개설 강의가 있으면 수강신청 메뉴에서 신청합니다.</td>
            </tr>
            <tr>
              <td>3</td>
              <td className="left">맞는 펀딩이 있으면 상세를 확인하고 신청합니다. (펀딩마다 한 번, 여러 펀딩 신청 가능)</td>
            </tr>
            <tr>
              <td>4</td>
              <td className="left">맞는 후보가 없으면 새 펀딩을 열어 같은 수요를 모읍니다.</td>
            </tr>
            <tr>
              <td>5</td>
              <td className="left">
                목표 인원에 도달한 펀딩은 학기말에 담당 부서(전공은 학과, 교양은 교양 담당 부서, 비교과는 운영 부서)가 검토합니다.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ReviewList() {
  const { version } = useSession()
  const [items, setItems] = useState<ReviewItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    api
      .reviewItems()
      .then((res) => alive && setItems(res.items))
      .catch((e: Error) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [version])

  return (
    <div>
      <SectionTitle total={items?.length ?? 0}>학기말 검토 목록</SectionTitle>
      {error && <Notice className="mb-[8px]">{error}</Notice>}
      <div className="dsu-table-wrap">
        <table className="dsu-table min-w-[640px]">
          <thead>
            <tr>
              <th>펀딩명</th>
              <th>형태</th>
              <th>신청 인원 / 목표</th>
              <th>검토 부서</th>
              <th>등록 일시</th>
            </tr>
          </thead>
          <tbody>
            {items?.map((r) => (
              <tr key={r.funding_id}>
                <td className="left">{r.title}</td>
                <td>
                  {r.form !== r.kind && `${r.form} · `}
                  <KindText kind={r.kind} />
                </td>
                <td>
                  <CountText f={r} />
                </td>
                <td>{r.review_department}</td>
                <td>{r.registered_at.replace('T', ' ')}</td>
              </tr>
            ))}
            {items && items.length === 0 && (
              <tr>
                <td colSpan={5} className="!py-4 text-warn">
                  목표 인원에 도달한 펀딩이 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <Notice className="mt-[10px] text-[13px]">
        ※ 목표 인원에 도달한 펀딩이 자동으로 등록됩니다. 신청 취소로 목표에 못 미치면 목록에서 빠집니다.
        <br />※ 계획서 갱신 · 엑셀 다운로드 · 신고 처리 · 기준 설정 화면은 준비 중입니다.
      </Notice>
    </div>
  )
}
