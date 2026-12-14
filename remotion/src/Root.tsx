import { Composition, Still } from 'remotion';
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
    <Still
      id="Thumbnail"
      component={Thumbnail}
      defaultProps={{} as ThumbnailProps}
      calculateMetadata={({ props }) => ({ width: props.width, height: props.height })}
    />
  </>
);
