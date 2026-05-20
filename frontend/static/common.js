"use strict";

const THEME_COLORS = ["#C0E1D2", "#DC9B9B", "#E5EEE4", "#F6F4E8", "#a8d4c4", "#e8b4b4"];

function buildParticles() {
  const container = document.getElementById("particles");
  if (!container) return;
  container.innerHTML = "";
  const colours = ["#C0E1D2", "#DC9B9B", "#8eb8a8", "#E5EEE4"];
  for (let i = 0; i < 28; i++) {
    const p = document.createElement("div");
    p.className = "particle";
    const sz = Math.random() * 4 + 2;
    const col = colours[i % colours.length];
    p.style.cssText = `
      width:${sz}px;height:${sz}px;background:${col};
      left:${Math.random() * 100}%;bottom:-10px;position:absolute;
      animation:float ${Math.random() * 14 + 12}s linear infinite;
      animation-delay:${Math.random() * 18}s;
      box-shadow:0 0 ${sz * 2}px ${col}88;
    `;
    container.appendChild(p);
  }
}

document.addEventListener("DOMContentLoaded", buildParticles);
