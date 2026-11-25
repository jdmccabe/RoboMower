export type MapLayer = 'lawn' | 'incidents' | 'terrain' | 'coverage'
export function LawnMap({layer = 'lawn'}: {layer?: MapLayer}) {
  return <div className="lawn-map"><svg viewBox="0 0 900 500" role="img" aria-label={`Synthetic example lawn with ${layer} layer`}>
    <defs>
      <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#c9d2c5" strokeWidth=".6" opacity=".5"/></pattern>
      <pattern id="stripes" width="28" height="28" patternUnits="userSpaceOnUse" patternTransform="rotate(-26)"><rect width="14" height="28" fill="#8eb695" opacity=".24"/></pattern>
      <clipPath id="grass"><path d="M287 94H719Q753 94 753 128V343Q753 377 718 377H430V329H291Z"/></clipPath>
      <radialGradient id="hotspot"><stop stopColor="#e78657" stopOpacity=".7"/><stop offset="1" stopColor="#e78657" stopOpacity="0"/></radialGradient>
      <linearGradient id="slope" x2="1" y2="1"><stop stopColor="#78ad90"/><stop offset=".55" stopColor="#d4c87b"/><stop offset="1" stopColor="#c88960"/></linearGradient>
    </defs>
    <rect width="900" height="500" fill="#edf0e7"/><rect width="900" height="500" fill="url(#grid)"/>
    <path d="M-10 427L166 427Q206 426 206 385V290" fill="none" stroke="#d1cbbd" strokeWidth="30"/>
    <rect x="105" y="174" width="170" height="168" rx="8" fill="#d6d0c0" stroke="#c2bbaa" strokeWidth="2"/>
    <path d="M97 187L190 125 283 187V207H97Z" fill="#c2b7a2" stroke="#a99f8c" strokeWidth="2"/>
    <rect x="124" y="221" width="34" height="47" rx="3" fill="#ede9df"/><rect x="219" y="221" width="34" height="47" rx="3" fill="#ede9df"/><rect x="172" y="277" width="38" height="65" fill="#b0a58f"/>
    <path d="M287 94H719Q753 94 753 128V343Q753 377 718 377H430V329H291Z" fill="#c6d9ba" stroke="#6f986d" strokeWidth="2.5"/>
    <g clipPath="url(#grass)"><rect x="280" y="75" width="500" height="330" fill="url(#stripes)"/>
      {layer === 'coverage' && <><path d="M290 95H555V378H290Z" fill="#499479" opacity=".42"/><path d="M555 95H756V378H555Z" fill="#d9a96c" opacity=".5"/></>}
      {layer === 'terrain' && <rect x="287" y="94" width="468" height="285" fill="url(#slope)" opacity=".65"/>}
      {layer === 'incidents' && <><circle cx="700" cy="329" r="72" fill="url(#hotspot)"/><circle cx="345" cy="130" r="53" fill="url(#hotspot)"/><circle cx="614" cy="112" r="46" fill="url(#hotspot)"/></>}
    </g>
    <path d="M486 415H711Q734 415 734 439V465H486Z" fill="#d7dfc5" stroke="#98ac81" strokeWidth="2" strokeDasharray="5 5"/>
    <path d="M91 357H172V424H91Q70 424 70 402V378Q70 357 91 357Z" fill="#d7dfc5" stroke="#98ac81" strokeWidth="2" strokeDasharray="5 5"/>
    <path d="M280 345L307 353 382 401 484 438" fill="none" stroke="#8a9e77" strokeWidth="4" strokeDasharray="8 7"/><rect x="259" y="333" width="24" height="22" rx="4" fill="#567760"/>
    <path d="M544 203H694V225H527V247H694V269H516V291H647" fill="none" stroke="#f9fcf5" strokeWidth="3.5" strokeLinecap="round"/>
    {[[374,405],[420,427],[775,173],[788,241],[780,313],[317,56]].map(([x,y],i) => <g key={i}><circle cx={x+3} cy={y+5} r="22" fill="#566e46" opacity=".1"/><circle cx={x} cy={y} r="21" fill="#9db491"/><circle cx={x-5} cy={y-4} r="15" fill="#adbf9f"/></g>)}
    <circle cx="644" cy="292" r="26" fill="#39765c" opacity=".12"/><g transform="translate(644 292) rotate(-25)"><rect x="-14" y="-17" width="28" height="34" rx="11" fill="#254a3e"/><rect x="-9" y="-12" width="18" height="24" rx="8" fill="#517665"/><rect x="-4" y="-7" width="8" height="6" rx="2" fill="#e4a776"/></g>
    <g fill="#4d6752" fontSize="12" fontWeight="600"><text x="461" y="163">MAIN LAWN</text><text x="572" y="449">ORCHARD</text><text x="86" y="394">SIDE LAWN</text></g><text x="185" y="316" textAnchor="middle" fill="#807761" fontSize="11">HOME</text>
    <g transform="translate(824 48)" fill="#61725e"><path d="M0 0L-5 18 0 14 5 18Z"/><text y="-7" fontSize="10" textAnchor="middle">N</text></g>
  </svg><span className="map-source">Example lawn · synthetic data</span></div>
}
