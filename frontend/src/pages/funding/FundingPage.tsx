import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Funding } from '../../api'
import { CountText, DDay, formLabel, KindText, Notice, SectionTitle, StatusText, Tabs } from '../../components/ui'
import { confirmDialog } from '../../components/ConfirmDialog'
import { GuideBox } from '../../components/GuideBox'
import { useSession } from '../../session'
import { ModerationTab } from '../admin/ModerationTab'
import { ReviewTab } from '../admin/ReviewTab'
import { SettingsTab } from '../admin/SettingsTab'
import { FindTab } from './FindTab'
import { MessagesTab, MyFundings } from './MessagesTab'
import { NewFundingTab } from './NewFundingTab'

const STUDENT_TABS = [
  { key: 'find', label: '펀딩 찾기' },
  { key: 'new', label: '새 펀딩' },
  { key: 'mine', label: '내 신청 내역' },
  { key: 'messages', label: '의견 메시지' },
  { key: 'notice', label: '유의 사항' },
] as const
const PROFESSOR_TABS = [
  { key: 'find', label: '펀딩 찾기' },
  { key: 'new', label: '주제 등록' },
  { key: 'mine', label: '내 주제' },
  { key: 'messages', label: '의견 메시지' },
  { key: 'notice', label: '유의 사항' },
] as const
const ADMIN_TABS = [
  { key: 'review', label: '학기말 검토 목록' },
  { key: 'moderation', label: '신고 처리' },
  { key: 'settings', label: '기준 설정' },
  { key: 'find', label: '펀딩 현황' },
] as const

type TabKey = 'find' | 'new' | 'mine' | 'messages' | 'notice' | 'review' | 'moderation' | 'settings'
type FindStart = { query?: string; fundingId?: number; message?: string; shareTitle?: string }

/** 강의 펀딩 시스템: 수강신청 사이트 안의 메뉴 하나. 학생·교수·관리자 계정에 따라 탭이 달라진다. */
export function FundingPage() {
  const { user, bump } = useSession()
  const [params, setParams] = useSearchParams()
  // 친구가 보낸 공유 링크(/funding?share=펀딩명)로 들어오면 그 펀딩을 찾아 바로 보여 준다
  const [findStart, setFindStart] = useState<FindStart | null>(() => {
    const share = params.get('share')
    return share ? { shareTitle: share } : null
  })
  useEffect(() => {
    if (params.get('share')) setParams({}, { replace: true }) // 새로고침해도 다시 검색하지 않게 주소를 정리한다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const [findKey, setFindKey] = useState(0)
  const tabs = user.role === 'admin' ? ADMIN_TABS : user.role === 'professor' ? PROFESSOR_TABS : STUDENT_TABS
  const requested = params.get('tab') as TabKey | null
  const tab: TabKey = tabs.some((t) => t.key === requested) ? requested! : tabs[0].key
  const go = (key: TabKey) => setParams(key === tabs[0].key ? {} : { tab: key })
  // 다른 탭에서 '펀딩 찾기'로 넘길 때: 검색어나 방금 연 펀딩을 들고 간다
  const openFind = (start: FindStart) => {
    setFindStart(start)
    setFindKey((k) => k + 1)
    go('find')
  }

  return (
    <div>
      <Tabs
        tabs={tabs}
        value={tab}
        onChange={(key) => {
          setFindStart(null)
          go(key)
        }}
      />
      {user.role === 'student' && (tab === 'find' || tab === 'notice') && <GuideBox />}
      {tab === 'find' && (
        <FindTab
          key={findKey}
          start={findStart}
          newLabel={user.role === 'student' ? '새 펀딩' : user.role === 'professor' ? '주제 등록' : null}
          onNewFunding={() => go('new')}
        />
      )}
      {tab === 'new' && (
        <NewFundingTab
          onOpenSearch={(query) => openFind({ query })}
          onCreated={(fundingId, message) => {
            bump()
            openFind({ fundingId, message })
          }}
        />
      )}
      {tab === 'mine' &&
        (user.role === 'professor' ? (
          <>
            <MyFundings title="나를 희망 교수로 지목한 펀딩" nominated />
            <MyFundings title="내가 올린 주제" />
          </>
        ) : (
          <>
            <MyApplications />
            <MyFundings title="내가 연 펀딩" />
          </>
        ))}
      {tab === 'messages' && <MessagesTab />}
      {tab === 'notice' && <NoticeTab />}
      {tab === 'review' && <ReviewTab />}
      {tab === 'moderation' && <ModerationTab />}
      {tab === 'settings' && <SettingsTab />}
    </div>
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
    const body = f.is_owner
      ? `내가 연 펀딩 '${f.title}'의 내 신청(개설자 1표)을 취소할까요?\n펀딩은 그대로 남고 인원이 1명 줄어듭니다. 목표 인원에 못 미치게 되면 '모집 중'으로 돌아갑니다.`
      : `'${f.title}' 신청을 취소할까요?\n취소하면 인원이 바로 다시 집계됩니다.`
    if (!(await confirmDialog({ title: '신청 취소', body, okLabel: '신청 취소', danger: true }))) return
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
        <div className="dsu-table-wrap application-history">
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
                  <td data-label="형태">
                    <KindText kind={f.kind} />
                  </td>
                  <td className="left application-title" data-label="펀딩명">
                    <span>
                      {f.title}
                      {f.is_owner && <span className="dsu-badge ml-1">내가 연 펀딩 · 개설자 1표</span>}
                    </span>
                  </td>
                  <td data-label="희망 형태">{formLabel(f)}</td>
                  <td data-label="신청 인원 / 목표">
                    <CountText f={f} />
                  </td>
                  <td data-label="마감">
                    <DDay f={f} />
                  </td>
                  <td data-label="상태">
                    <StatusText f={f} />
                  </td>
                  <td data-label="신청 일시">{f.applied_at?.replace('T', ' ')}</td>
                  <td className="application-action">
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
              <td className="left">학습 목표를 비교합니다. 맞는 개설 강의가 있으면 수강신청 기간에 수강신청 메뉴에서 신청합니다.</td>
            </tr>
            <tr>
              <td>3</td>
              <td className="left">맞는 펀딩이 있으면 상세를 확인하고 신청합니다. (펀딩마다 한 번, 여러 펀딩 신청 가능)</td>
            </tr>
            <tr>
              <td>4</td>
              <td className="left">맞는 후보가 없으면 새 펀딩을 열어 같은 수요를 모읍니다. AI가 제목·설명·계획서 초안을 만들어 줍니다.</td>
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
