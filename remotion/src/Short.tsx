import React from 'react';
import { AbsoluteFill, Audio, Sequence, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { FONT, fit } from './look';
import { Beat, useProgram } from './program';

type Caption = { text: string; from: number; frames: number };
// audio is a path under the media server's root, which the render server puts in media
export type Props = {
  fps: number; width: number; height: number; total: number; audio: string; program: string;
  beats: Beat[]; captions: Caption[]; media: string;
};

const CaptionLine: React.FC<{ text: string }> = ({ text }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 14, stiffness: 160 } });
  return (
    <div style={{
      position: 'absolute', left: '6%', right: '12%', top: '68%', textAlign: 'center', fontFamily: FONT, fontWeight: 700,
      fontSize: fit(text, 900, 76), lineHeight: 1.15, color: 'white', scale: String(0.85 + 0.15 * p),
      textShadow: '0 0 6px rgba(0,0,0,0.9), 0 6px 24px rgba(0,0,0,0.6)', WebkitTextStroke: '3px rgba(0,0,0,0.85)', paintOrder: 'stroke fill',
    }}>{text}</div>
  );
};

// the animation Claude wrote for this video, under the subtitles and the voiceover the bot adds
export const Short: React.FC<Props> = ({ audio, program, beats, captions, media }) => {
  const { Animation } = useProgram(program);
  return (
    <AbsoluteFill style={{ background: 'white' }}>
      <Animation beats={beats} />
      {captions.map((c, i) => (
        <Sequence key={i} from={c.from} durationInFrames={c.frames}><CaptionLine text={c.text} /></Sequence>
      ))}
      <Audio src={`${media}/${audio}`} />
    </AbsoluteFill>
  );
};
