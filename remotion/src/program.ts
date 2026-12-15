import React, { useMemo } from 'react';
import * as Remotion from 'remotion';

export type Beat = { from: number; frames: number };
type Program = { Animation: React.FC<{ beats: Beat[] }>; coverFrame?: number };

// the only modules the animation may import; the renderer has already refused any other
const MODULES: Record<string, unknown> = { react: React, remotion: Remotion };

const load = (program: string): Program => {
  const module = { exports: {} as Partial<Program> };
  const require = (name: string) => {
    if (!(name in MODULES)) throw new Error(`the animation imports ${name}, only react and remotion are available`);
    return MODULES[name];
  };
  new Function('require', 'module', 'exports', program)(require, module, module.exports);
  if (typeof module.exports.Animation !== 'function') throw new Error('the animation does not export the Animation component');
  return module.exports as Program;
};

export const useProgram = (program: string) => useMemo(() => load(program), [program]);
