import { Composition } from 'remotion';
import { Short, Props } from './Short';
import { Thumbnail, ThumbnailProps } from './Thumbnail';

export const Root = () => (
  <>
    <Composition
      id="Short"
      component={Short}
      defaultProps={{} as Props}
      calculateMetadata={({ props }) => ({
        durationInFrames: props.total, fps: props.fps, width: props.width, height: props.height,
      })}
    />
    {/* a composition, not a Still, so the animation sees the video's fps at the cover frame */}
    <Composition
      id="Thumbnail"
      component={Thumbnail}
      defaultProps={{} as ThumbnailProps}
      calculateMetadata={({ props }) => ({
        durationInFrames: 1, fps: props.fps, width: props.width, height: props.height,
      })}
    />
  </>
);
