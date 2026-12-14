import React from 'react';
import { AbsoluteFill, continueRender, delayRender, staticFile, useCurrentFrame } from 'remotion';
import { loadFont } from '@remotion/fonts';

export const FONT = 'Montserrat';
const fontLoaded = delayRender('font');
loadFont({ family: FONT, url: staticFile('Montserrat-Bold.ttf'), weight: '700' }).then(() => continueRender(fontLoaded));

export type Palette = { from: string; to: string; accent: string; text: string; card: string };
export const PALETTES: Record<string, Palette> = {
  midnight: { from: '#0b1026', to: '#243b7a', accent: '#5ce1e6', text: '#ffffff', card: 'rgba(255,255,255,0.10)' },
  sunset: { from: '#ff512f', to: '#b3166b', accent: '#ffe66d', text: '#ffffff', card: 'rgba(0,0,0,0.18)' },
  ocean: { from: '#00365e', to: '#0096b7', accent: '#ffd166', text: '#ffffff', card: 'rgba(255,255,255,0.12)' },
  forest: { from: '#0c3326', to: '#2d6a4f', accent: '#f4d35e', text: '#ffffff', card: 'rgba(255,255,255,0.10)' },
  candy: { from: '#ff9a9e', to: '#a18cd1', accent: '#3a0ca3', text: '#1b1b2f', card: 'rgba(255,255,255,0.45)' },
  mono: { from: '#0e0e0e', to: '#2e2e2e', accent: '#ff3b47', text: '#ffffff', card: 'rgba(255,255,255,0.08)' },
};

// slowly moving, so even a long scene never looks frozen
export const Background: React.FC<{ kind: string; palette: Palette }> = ({ kind, palette }) => {
  const f = useCurrentFrame();
  const angle = 160 + Math.sin(f / 90) * 20;
  const base = <AbsoluteFill style={{ background: `linear-gradient(${angle}deg, ${palette.from}, ${palette.to})` }} />;
  const line = palette.text === '#ffffff' ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
  const layer: Record<string, React.CSSProperties> = {
    gradient: {
      background: `radial-gradient(circle at ${50 + Math.sin(f / 60) * 25}% ${35 + Math.cos(f / 75) * 15}%, ${palette.accent}55, transparent 45%)`,
    },
    grid: {
      backgroundImage: `linear-gradient(${line} 2px, transparent 2px), linear-gradient(90deg, ${line} 2px, transparent 2px)`,
      backgroundSize: '90px 90px', backgroundPosition: `0 ${f * 0.8}px`,
    },
    dots: {
      backgroundImage: `radial-gradient(${line} 5px, transparent 6px)`,
      backgroundSize: '60px 60px', backgroundPosition: `${f * 0.5}px ${f * 0.3}px`,
    },
    rays: {
      background: `repeating-conic-gradient(from ${f * 0.3}deg at 50% 40%, ${line} 0deg 8deg, transparent 8deg 22deg)`,
    },
  };
  return <AbsoluteFill>{base}<AbsoluteFill style={layer[kind] ?? layer.gradient} /></AbsoluteFill>;
};

// the largest size at which the text fits the width in at most `lines` lines, never breaking a word
export const fit = (text: string, width: number, max: number, lines = 3) => {
  const longest = Math.max(...text.split(/\s+/).map((w) => w.length), Math.ceil(text.length / lines));
  return Math.min(max, width / (0.62 * longest));
};
