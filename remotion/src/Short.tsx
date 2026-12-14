import React from 'react';
import { AbsoluteFill, Audio, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { Background, FONT, PALETTES, Palette, fit } from './look';

type Bar = { label: string; value: number };
type Scene = {
  type: 'title' | 'number' | 'list' | 'compare' | 'quote' | 'icon' | 'chart';
  background: string; transition: 'cut' | 'fade' | 'slide' | 'zoom' | 'wipe'; direction: 'left' | 'right' | 'up' | 'down';
  kicker: string; title: string; value: string; label: string; items: string[]; left: string; right: string;
  emoji: string; bars: Bar[]; from: number; frames: number; tframes: number;
};
type Caption = { text: string; from: number; frames: number };
// audio is a path under the media server's root, which the render server puts in media
export type Props = {
  fps: number; width: number; height: number; total: number; palette: string; audio: string;
  scenes: Scene[]; captions: Caption[]; media: string;
};

// Shorts cover the bottom fifth with their buttons and the right edge with the actions
const AREA: React.CSSProperties = {
  position: 'absolute', left: '7%', right: '12%', top: '13%', height: '50%',
  display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', gap: 36,
  fontFamily: FONT, fontWeight: 700, textAlign: 'center',
};

const usePop = (delay = 0) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: f - delay, fps, config: { damping: 14, stiffness: 160 } });
};

const Pop: React.FC<{ delay?: number; from?: 'below' | 'left' | 'right'; children: React.ReactNode; style?: React.CSSProperties }> = (
  { delay = 0, from = 'below', children, style },
) => {
  const p = usePop(delay);
  const shift = { below: `0 ${(1 - p) * 60}px`, left: `${(p - 1) * 300}px 0`, right: `${(1 - p) * 300}px 0` }[from];
  return <div style={{ opacity: Math.min(p * 1.5, 1), translate: shift, ...style }}>{children}</div>;
};

const Kicker: React.FC<{ text: string; palette: Palette }> = ({ text, palette }) => (text ? (
  <Pop>
    <div style={{
      fontSize: 38, letterSpacing: '0.12em', textTransform: 'uppercase', color: palette.from,
      background: palette.accent, padding: '12px 28px', borderRadius: 999,
    }}>{text}</div>
  </Pop>
) : null);

// each word comes in after the one before
const Words: React.FC<{ text: string; size: number; color: string; step?: number }> = ({ text, size, color, step = 3 }) => (
  <div style={{ fontSize: size, lineHeight: 1.12, color, display: 'flex', flexWrap: 'wrap', justifyContent: 'center', columnGap: size * 0.28 }}>
    {text.split(/\s+/).map((word, i) => <Pop key={i} delay={4 + i * step}><span>{word}</span></Pop>)}
  </div>
);

const counted = (value: string, p: number) => {
  const m = /^(\D*)(\d+(?:[.,]\d+)?)(.*)$/.exec(value);
  if (!m) return value;
  const target = Number(m[2].replace(',', '.'));
  const decimals = (m[2].split(/[.,]/)[1] ?? '').length;
  return m[1] + (target * p).toFixed(decimals).replace('.', m[2].includes(',') ? ',' : '.') + m[3];
};

const Number_: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [4, Math.min(40, s.frames * 0.6)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const eased = 1 - (1 - p) ** 3;
  return (
    <>
      <Kicker text={s.kicker} palette={palette} />
      <Pop><div style={{ fontSize: fit(s.value, 760, 260), color: palette.accent, lineHeight: 1 }}>{counted(s.value, eased)}</div></Pop>
      <Words text={s.label} size={fit(s.label, 820, 72)} color={palette.text} />
    </>
  );
};

const List: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  // the items arrive over the first half of the scene, so they keep pace with the voice
  const step = Math.max(6, Math.round((s.frames * 0.5) / s.items.length));
  return (
    <>
      <Words text={s.title} size={fit(s.title, 820, 84)} color={palette.text} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 22, width: '100%' }}>
        {s.items.map((item, i) => (
          <Pop key={i} delay={10 + i * step} from="left">
            <div style={{
              display: 'flex', alignItems: 'center', gap: 24, background: palette.card, borderRadius: 28,
              padding: '22px 30px', fontSize: fit(item, 640, 52), color: palette.text, textAlign: 'left',
            }}>
              <span style={{ color: palette.from, background: palette.accent, borderRadius: 999, minWidth: 64, height: 64, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 36 }}>{i + 1}</span>
              {item}
            </div>
          </Pop>
        ))}
      </div>
    </>
  );
};

const Compare: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  const card = (text: string, from: 'left' | 'right', delay: number) => (
    <Pop delay={delay} from={from} style={{ flex: 1 }}>
      <div style={{
        background: palette.card, borderRadius: 32, padding: '60px 20px', fontSize: fit(text, 340, 64), color: palette.text,
        minHeight: 360, display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}>{text}</div>
    </Pop>
  );
  return (
    <>
      {s.title ? <Words text={s.title} size={fit(s.title, 820, 70)} color={palette.text} /> : <Kicker text={s.kicker} palette={palette} />}
      <div style={{ display: 'flex', gap: 24, width: '100%', alignItems: 'center' }}>
        {card(s.left, 'left', 6)}
        <Pop delay={14}><div style={{ fontSize: 56, color: palette.accent }}>VS</div></Pop>
        {card(s.right, 'right', 10)}
      </div>
    </>
  );
};

const Quote: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => (
  <>
    <Pop><div style={{ fontSize: 220, lineHeight: 0.6, color: palette.accent }}>“</div></Pop>
    <Words text={s.title} size={fit(s.title, 820, 70)} color={palette.text} step={2} />
    {s.label ? <Pop delay={20}><div style={{ fontSize: 44, color: palette.accent }}>— {s.label}</div></Pop> : null}
  </>
);

const Icon: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  const f = useCurrentFrame();
  const p = usePop();
  return (
    <>
      <div style={{ fontSize: 260, scale: String(p), rotate: `${Math.sin(f / 12) * 6}deg` }}>{s.emoji}</div>
      <Words text={s.title} size={fit(s.title, 820, 90)} color={palette.text} />
    </>
  );
};

const Chart: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  const f = useCurrentFrame();
  const max = Math.max(...s.bars.map((b) => b.value), 1);
  return (
    <>
      <Words text={s.title} size={fit(s.title, 820, 72)} color={palette.text} />
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 28, height: 560, width: '100%' }}>
        {s.bars.map((bar, i) => {
          const grow = interpolate(f, [8 + i * 6, 38 + i * 6], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
          return (
            <div key={i} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12, height: '100%', justifyContent: 'flex-end' }}>
              <div style={{ fontSize: 40, color: palette.text, opacity: grow }}>{(bar.value * grow).toLocaleString('en-US', { maximumFractionDigits: 1 })}</div>
              <div style={{ width: '100%', height: `${(bar.value / max) * 70 * (1 - (1 - grow) ** 3)}%`, background: palette.accent, borderRadius: '18px 18px 6px 6px' }} />
              <div style={{ fontSize: fit(bar.label, 170, 34), color: palette.text }}>{bar.label}</div>
            </div>
          );
        })}
      </div>
    </>
  );
};

const Content: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  switch (s.type) {
    case 'number': return <Number_ s={s} palette={palette} />;
    case 'list': return <List s={s} palette={palette} />;
    case 'compare': return <Compare s={s} palette={palette} />;
    case 'quote': return <Quote s={s} palette={palette} />;
    case 'icon': return <Icon s={s} palette={palette} />;
    case 'chart': return <Chart s={s} palette={palette} />;
    default: return (
      <>
        <Kicker text={s.kicker} palette={palette} />
        <Words text={s.title} size={fit(s.title, 820, 120)} color={palette.text} />
      </>
    );
  }
};

// a scene enters over its first tframes, on top of the previous one, which stays until it is covered
const SceneLayer: React.FC<{ s: Scene; palette: Palette }> = ({ s, palette }) => {
  const f = useCurrentFrame();
  const p = s.tframes ? Math.min(f / s.tframes, 1) : 1;
  const e = 1 - (1 - p) ** 3;
  const [dx, dy] = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }[s.direction];
  const style: React.CSSProperties = {};
  if (s.transition === 'fade') style.opacity = e;
  if (s.transition === 'slide') style.translate = `${-dx * (1 - e) * 100}% ${-dy * (1 - e) * 100}%`;
  if (s.transition === 'zoom') Object.assign(style, { opacity: e, scale: String(1.25 - 0.25 * e) });
  if (s.transition === 'wipe') {
    const q = 100 - 100 * e;
    style.clipPath = { right: `inset(0 ${q}% 0 0)`, left: `inset(0 0 0 ${q}%)`, down: `inset(0 0 ${q}% 0)`, up: `inset(${q}% 0 0 0)` }[s.direction];
  }
  return (
    <AbsoluteFill style={style}>
      <Background kind={s.background} palette={palette} />
      <Sequence from={s.tframes} layout="none"><div style={AREA}><Content s={s} palette={palette} /></div></Sequence>
    </AbsoluteFill>
  );
};

const CaptionLine: React.FC<{ text: string }> = ({ text }) => {
  const p = usePop();
  return (
    <div style={{
      position: 'absolute', left: '6%', right: '12%', top: '68%', textAlign: 'center', fontFamily: FONT, fontWeight: 700,
      fontSize: fit(text, 900, 76), lineHeight: 1.15, color: 'white', scale: String(0.85 + 0.15 * p),
      textShadow: '0 0 6px rgba(0,0,0,0.9), 0 6px 24px rgba(0,0,0,0.6)', WebkitTextStroke: '3px rgba(0,0,0,0.85)', paintOrder: 'stroke fill',
    }}>{text}</div>
  );
};

export const Short: React.FC<Props> = ({ palette, audio, scenes, captions, media }) => {
  const colors = PALETTES[palette] ?? PALETTES.midnight;
  return (
    <AbsoluteFill style={{ background: colors.from }}>
      {scenes.map((s, i) => (
        <Sequence key={i} from={s.from - s.tframes} durationInFrames={s.frames + s.tframes}>
          <SceneLayer s={s} palette={colors} />
        </Sequence>
      ))}
      {captions.map((c, i) => (
        <Sequence key={`c${i}`} from={c.from} durationInFrames={c.frames}><CaptionLine text={c.text} /></Sequence>
      ))}
      <Audio src={`${media}/${audio}`} />
    </AbsoluteFill>
  );
};
