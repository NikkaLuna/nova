import { useId } from "react";

export function Moon() {
  const pearl = useId();
  const highlight = useId();
  return <svg className="moon" viewBox="0 0 82 92" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id={pearl} x1="4" y1="20" x2="72" y2="75" gradientUnits="userSpaceOnUse">
        <stop stopColor="#fff5e4" />
        <stop offset=".24" stopColor="#cbcfe0" />
        <stop offset=".43" stopColor="#a49fbc" />
        <stop offset=".65" stopColor="#eac3d4" />
        <stop offset=".85" stopColor="#e3e0d6" />
        <stop offset="1" stopColor="#b491b1" />
      </linearGradient>
      <linearGradient id={highlight} x1="11" y1="41" x2="60" y2="52" gradientUnits="userSpaceOnUse">
        <stop stopColor="#fff3dd" />
        <stop offset=".42" stopColor="#cfbace" stopOpacity=".15" />
        <stop offset="1" stopColor="#fff9ed" />
      </linearGradient>
    </defs>
    <path d="M55 5C27 3 7 24 5 47c-2 24 14 41 37 42 16 1 30-6 37-18-15 10-33 8-45-3C13 47 27 13 55 5Z" fill={`url(#${pearl})`} stroke="#f7e8ed" strokeOpacity=".6" />
    <path d="M52 7C23 13 9 37 12 57c4 23 30 36 58 22-21 10-42 3-51-13C7 45 23 16 52 7Z" fill={`url(#${highlight})`} opacity=".72" />
    <path d="M60 24c2 12 4 15 16 17-12 1-14 4-16 17-2-13-4-16-16-17 12-2 14-5 16-17Z" fill="#f1dbe5" />
  </svg>;
}

export function Orbit() {
  return <svg viewBox="0 0 80 54" className="orbit" fill="none" aria-hidden="true">
    <ellipse cx="40" cy="29" rx="37" ry="10" transform="rotate(-26 40 29)" stroke="currentColor" />
    <path d="M45 3c2 11 4 13 16 15-12 2-14 5-16 16-2-11-4-14-16-16C41 16 43 14 45 3ZM8 40c1 5 2 6 7 7-5 1-6 2-7 7-1-5-2-6-7-7 5-1 6-2 7-7Zm64-31 5 4-6 5 1-5Z" fill="currentColor" />
  </svg>;
}

const points = [
  [8, 165], [48, 182], [107, 150], [130, 82], [170, 106], [213, 67], [222, 123],
  [224, 161], [251, 100], [287, 39], [318, 110], [355, 62], [368, 89], [375, 4], [378, 39],
  [405, 47], [417, 74], [434, 59], [434, 111], [464, 181], [443, 166], [482, 68],
  [520, 130], [535, 19], [558, 166], [580, 140], [585, 50], [593, 80], [608, 1], [628, 169],
  [648, 102], [655, 14], [667, 73], [684, 146], [709, 157], [715, 109], [705, 178], [650, 192],
];
const links = points.flatMap(([x, y], index) =>
  points.slice(index + 1).map(([nextX, nextY]) => ({
    x, y, nextX, nextY, length: Math.hypot(nextX - x, nextY - y),
  })).filter(line => line.length < 100));

export function Constellation() {
  return <div className="sky" aria-hidden="true">
    <div className="shimmer" />
    <svg className="constellation" viewBox="0 0 720 215" preserveAspectRatio="xMaxYMin meet">
      {links.map(({ x, y, nextX, nextY, length }, index) =>
        <line key={index} x1={x} y1={y} x2={nextX} y2={nextY}
          stroke="#ebe4f1" opacity={(100 - length) / 270} />)}
      {points.map(([x, y], index) => <circle key={index} cx={x} cy={y}
        r={index % 4 === 0 ? 2 : 1.45} fill="#fff6ee"
        className={index % 3 === 0 ? "twinkle" : undefined}
        style={{ animationDelay: `${-(index % 11)}s` }} opacity={index % 3 ? ".63" : ".86"} />)}
    </svg>
  </div>;
}
