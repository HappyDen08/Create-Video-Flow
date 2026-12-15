import React from 'react';
import { AbsoluteFill, Freeze } from 'remotion';
import { FONT, fit } from './look';
import { Beat, useProgram } from './program';

export type ThumbnailProps = { width: number; height: number; fps: number; total: number; program: string; beats: Beat[]; text: string };

// the frame of the animation Claude chose for the cover, with the cover text over its upper part
export const Thumbnail: React.FC<ThumbnailProps> = ({ program, beats, total, text }) => {
  const { Animation, coverFrame } = useProgram(program);
  const frame = Math.min(Math.max(Math.round(Number(coverFrame) || 0), 0), total - 1);
  return (
    <AbsoluteFill style={{ background: 'white' }}>
      <Freeze frame={frame}><Animation beats={beats} /></Freeze>
      <AbsoluteFill style={{ padding: '12% 8% 0', fontFamily: FONT, fontWeight: 700, textAlign: 'center' }}>
        <div style={{
          fontSize: fit(text, 900, 170), lineHeight: 1.05, textTransform: 'uppercase', color: 'white',
          WebkitTextStroke: '14px black', paintOrder: 'stroke fill', textShadow: '0 16px 40px rgba(0,0,0,0.5)',
        }}>{text}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
