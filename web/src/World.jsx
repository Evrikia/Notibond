import React from "react";
import { geoPath, geoEquirectangular } from "d3-geo";
import atlas from "world-atlas/land-110m.json";
import { feature } from "topojson-client";
const outline = geoPath(geoEquirectangular().translate([450, 218]).scale(145))(
  feature(atlas, atlas.objects.land),
);
const routes = [
  [216, 123, 464, 103, 88],
  [216, 123, 332, 248, 70],
  [332, 248, 464, 103, 67],
  [464, 103, 680, 165, 104],
  [680, 165, 806, 127, 74],
  [464, 103, 530, 215, 43],
  [530, 215, 680, 165, 51],
  [530, 215, 332, 248, 62],
  [806, 127, 794, 288, 66],
  [794, 288, 680, 165, 22],
  [123, 103, 216, 123, 54],
  [806, 127, 899, 74, 53],
  [530, 215, 794, 288, 36],
  [464, 103, 624, 74, 53],
  [624, 74, 806, 127, 48],
  [216, 123, 119, 243, 28],
  [216, 123, 530, 215, 39],
];
const nodes = [
  [216, 123, "US"],
  [332, 248, "BR"],
  [464, 103, "FR"],
  [530, 215, "KE"],
  [680, 165, "IN"],
  [806, 127, "JP"],
  [794, 288, "AU"],
  [123, 103, "CA"],
  [624, 74],
  [560, 115],
  [707, 220],
  [286, 166],
  [181, 155],
  [435, 119],
  [507, 85],
  [740, 126],
  [364, 201],
  [510, 272],
  [268, 103],
];
// Long directories can contain hundreds of different flag images. Only fetch
// the flags visible in the scroll container and a few rows beyond it.
const flagObserver =
  typeof IntersectionObserver === "undefined"
    ? null
    : new IntersectionObserver(
        (entries, observer) => {
          for (const { isIntersecting, target } of entries) {
            if (!isIntersecting) continue;
            target.classList.add(target.dataset.flag);
            observer.unobserve(target);
          }
        },
        { rootMargin: "160px" },
      );

function observeFlag(node) {
  if (!node) return;
  flagObserver.observe(node);
  return () => flagObserver.unobserve(node);
}

export function Flag({ code, lazy = false }) {
  const icon = "fi-" + code.toLowerCase();
  return lazy && flagObserver ? (
    <span
      key={icon}
      aria-hidden="true"
      className="fi"
      data-flag={icon}
      ref={observeFlag}
    />
  ) : (
    <span aria-hidden="true" className={"fi " + icon} />
  );
}
export default function World({ select, countries, info }) {
  return (
    <div className="world">
      <svg viewBox="0 0 900 330" aria-hidden="true">
        <defs>
          <pattern
            id="dots"
            width="4.5"
            height="4.5"
            patternUnits="userSpaceOnUse"
          >
            <circle cx="2" cy="2" r="1.43" fill="white" />
          </pattern>
          <mask id="land">
            <path d={outline} fill="url(#dots)" />
          </mask>
          <linearGradient id="sea" x1="0" x2=".2" y2="1">
            <stop stopColor="#1654b7" />
            <stop offset=".5" stopColor="#2889ff" />
            <stop offset="1" stopColor="#114397" />
          </linearGradient>
          <linearGradient id="arc" y1="0" x2="0" y2="1">
            <stop stopColor="#60cdff" />
            <stop offset="1" stopColor="#1777ff" stopOpacity=".5" />
          </linearGradient>
          <radialGradient id="glow">
            <stop stopColor="#b8ffff" />
            <stop offset=".18" stopColor="#48ceff" />
            <stop offset=".46" stopColor="#0084ff" stopOpacity=".52" />
            <stop offset="1" stopColor="#0077ff" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect
          mask="url(#land)"
          fill="url(#sea)"
          width="900"
          height="330"
          opacity=".79"
        />
        {routes.map(([x, y, u, v, h], i) => (
          <path
            key={i}
            d={`M${x} ${y} Q${(x + u) / 2} ${(y + v) / 2 - h} ${u} ${v}`}
            stroke="url(#arc)"
            strokeWidth={i < 5 ? 1.6 : 1.05}
            strokeDasharray={i % 3 === 2 ? "3 4" : ""}
            fill="none"
            opacity={i < 6 ? 0.93 : 0.63}
          />
        ))}
        {nodes.map(([x, y, code], i) => (
          <g key={i}>
            <circle cx={x} cy={y} r={code ? 20 : 11} fill="url(#glow)" />
            <circle cx={x} cy={y} r={code ? 3.3 : 1.9} fill="white" />
          </g>
        ))}
      </svg>
      {nodes.slice(0, 6).map(([x, y, code]) => (
        <button
          aria-label={info[code].name}
          key={code}
          title={info[code].name}
          onClick={() => select(code)}
          style={{ left: x / 9 + "%", top: y / 3.3 + "%" }}
          className={"pin " + (countries.includes(code) ? "selected" : "")}
        >
          <Flag code={code} />
        </button>
      ))}
    </div>
  );
}
