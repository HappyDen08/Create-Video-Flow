import React from 'react';
import { AbsoluteFill } from 'remotion';
import { Background, FONT, PALETTES, fit } from './look';

export type ThumbnailProps = { width: number; height: number; palette: string; background: string; text: string; emoji: string };

export const Thumbnail: React.FC<ThumbnailProps> = ({ palette, background, text, emoji }) => {
  const colors = PALETTES[palette] ?? PALETTES.midnight;
  return (
    <AbsoluteFill>
      <Background kind={background} palette={colors} />
      <AbsoluteFill style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 40,
        padding: '0 8% 20%', fontFamily: FONT, fontWeight: 700, textAlign: 'center',
      }}>
        {emoji ? <div style={{ fontSize: 300 }}>{emoji}</div> : null}
        <div style={{
          fontSize: fit(text, 900, 190), lineHeight: 1.05, textTransform: 'uppercase', color: colors.text,
          textShadow: `0 10px 0 ${colors.accent}, 0 20px 50px rgba(0,0,0,0.45)`,
        }}>{text}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
