/**
 * 머리말의 DSU 로고. 선으로 다시 그린 그림이라 화면 배율이 높아도(휴대폰·고해상도 모니터) 흐려지지 않는다 [결정 12.11]
 *
 * 전에는 실제 수강신청 사이트 화면에서 잘라 낸 208×54 그림(/dsu-logo.png)을 썼다. 원본이 그 크기라
 * 150% 이상 배율에서 늘어나 흐렸다. 자리·비율(208:54)·색은 그 그림에 맞췄다 [스크린샷]
 */
export function DsuLogo({ className }: { className?: string }) {
  const red = '#dd2540'
  const soft = '#f3a9b3' // 획이 접히는 자리의 옅은 색
  const stroke = { fill: 'none', strokeWidth: 7.4 } as const
  return (
    <svg viewBox="0 0 208 54" className={className} role="img" aria-label="DSU 동서대학교" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="dsu-bowl" gradientUnits="userSpaceOnUse" x1="13" y1="0" x2="23" y2="0">
          <stop offset="0" stopColor={soft} />
          <stop offset="1" stopColor={red} />
        </linearGradient>
        <linearGradient id="dsu-s" gradientUnits="userSpaceOnUse" x1="0" y1="27" x2="0" y2="35">
          <stop offset="0" stopColor={soft} />
          <stop offset="1" stopColor={red} />
        </linearGradient>
        <linearGradient id="dsu-u" gradientUnits="userSpaceOnUse" x1="0" y1="9.5" x2="0" y2="27">
          <stop offset="0" stopColor={soft} />
          <stop offset="1" stopColor={red} />
        </linearGradient>
      </defs>
      {/* D: 둥근 획 위에 세로 획 */}
      <path {...stroke} stroke="url(#dsu-bowl)" d="M13 13.2H16A14.8 14.8 0 0 1 16 42.8H13" />
      <path {...stroke} stroke={red} d="M9.7 9.5V46.5" />
      {/* S: 위 획과 아래 획 */}
      <path {...stroke} stroke="url(#dsu-s)" d="M50.6 27.8A7.3 7.3 0 0 1 50.6 42.4A7.3 7.3 0 0 1 43.98 38.19" />
      <path {...stroke} stroke={red} d="M57.22 17.41A7.3 7.3 0 0 0 50.6 13.2A7.3 7.3 0 0 0 50.6 27.8" />
      {/* U: 왼쪽 획에서 돌아 올라가는 오른쪽 획 */}
      <path {...stroke} stroke="url(#dsu-u)" d="M88.3 33.5V9.5" />
      <path {...stroke} stroke={red} d="M69.7 9.5V33.5A9.3 9.3 0 0 0 88.3 33.5" />
      <text x="98" y="21.3" fontSize="10" fill={red} textLength="101" lengthAdjust="spacingAndGlyphs">
        <tspan fontWeight="800">Dongseo</tspan>
        <tspan fontWeight="400"> University</tspan>
      </text>
      <text x="98" y="35.6" fontSize="10.5" fontWeight="800" fill={red} textLength="50" lengthAdjust="spacingAndGlyphs">
        동서대학교
      </text>
    </svg>
  )
}
