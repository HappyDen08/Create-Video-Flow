import { continueRender, delayRender, staticFile } from 'remotion';
import { loadFont } from '@remotion/fonts';

export const FONT = 'Montserrat';
const fontLoaded = delayRender('font');
loadFont({ family: FONT, url: staticFile('Montserrat-Bold.ttf'), weight: '700' }).then(() => continueRender(fontLoaded));

// the largest size at which the text fits the width in at most `lines` lines, never breaking a word
export const fit = (text: string, width: number, max: number, lines = 3) => {
  const longest = Math.max(...text.split(/\s+/).map((w) => w.length), Math.ceil(text.length / lines));
  return Math.min(max, width / (0.62 * longest));
};
