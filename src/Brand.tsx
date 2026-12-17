import { useId } from 'react'

export function BrandIcon() {
  return (
    <span className="brand-icon" aria-hidden="true">
      <img className="mist-art" width="42" height="42" alt="" src="./brand/mist.svg" />
      <img className="graphite-art" width="42" height="42" alt="" src="./brand/graphite.svg" />
    </span>
  )
}

export function SidebarArtwork() {
  const id = useId()
  return (
    <svg viewBox="0 0 200 176" aria-hidden="true" fill="none" strokeWidth=".85">
      <defs>
        <linearGradient id={id} x1="0%" x2="100%">
          <stop stopColor="#617fcf" />
          <stop offset=".5" stopColor="#a8aaff" />
          <stop offset="1" stopColor="#8bc0fa" />
        </linearGradient>
      </defs>
      <g className="mist-art" stroke="#608fe9" opacity=".23">
        {Array.from({ length: 21 }, (_, i) => (
          <path
            key={i}
            d={`M-32 ${75 + i * 3.95} C55 ${182 - i * 4}, 122 ${-3 + i * 9.5}, 238 ${62 + i * 2.8}`}
          />
        ))}
      </g>
      <g className="graphite-art" stroke={`url(#${id})`} opacity=".34">
        {Array.from({ length: 18 }, (_, i) => (
          <path
            key={i}
            d={`M-14 ${118 - i * 2.75} C55 ${115 + i * 2}, 75 ${4 + i * 2}, 105 ${62 + i * 4} S154 ${169 - i * 4},219 ${57 + i * 3}`}
          />
        ))}
      </g>
    </svg>
  )
}

// Theme-aware empty state. The backplates and timeline use the same palette as the controls.
export function MediaIllustration() {
  const id = useId()
  return (
    <svg viewBox="0 0 248 134" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id={id} x1="15%" y1="0%" x2="75%" y2="100%">
          <stop stopColor="var(--action)" stopOpacity=".26" />
          <stop offset="1" stopColor="var(--action)" stopOpacity=".04" />
        </linearGradient>
      </defs>
      <ellipse cx="125" cy="113" rx="70" ry="6" fill="var(--action)" opacity=".06" />
      <circle cx="45" cy="81" r="3" fill="var(--action)" opacity=".15" />
      <circle cx="204" cy="50" r="3.5" fill="var(--action)" opacity=".23" />
      <path
        d="M45 41h10m-5-5v10m139 47h8m-4-4v8"
        stroke="var(--action)"
        strokeWidth="2"
        strokeLinecap="round"
        opacity=".34"
      />
      <g stroke="var(--art-edge)" strokeWidth="1.2">
        <rect
          x="86"
          y="37"
          width="102"
          height="65"
          rx="11"
          fill="var(--wash)"
          transform="rotate(10 137 69)"
        />
        <rect
          x="61"
          y="31"
          width="106"
          height="70"
          rx="11"
          fill="var(--soft-blue)"
          transform="rotate(-11 114 66)"
        />
        <rect x="69" y="28" width="110" height="78" rx="11" fill="var(--field-bg)" />
      </g>
      <rect x="76" y="35" width="96" height="54" rx="7" fill={`url(#${id})`} />
      <path
        d="M119 52.7a2.5 2.5 0 0 1 3.8-2.1l14.1 9a2.5 2.5 0 0 1 0 4.2l-14.1 9a2.5 2.5 0 0 1-3.8-2.1Z"
        fill="var(--action)"
        opacity=".85"
      />
      <path d="M79 97h90" stroke="var(--art-edge)" strokeWidth="2" strokeLinecap="round" />
      <path d="M79 97h30" stroke="var(--action)" strokeWidth="2" strokeLinecap="round" />
      <circle cx="110" cy="97" r="2.8" fill="var(--action)" />
    </svg>
  )
}
