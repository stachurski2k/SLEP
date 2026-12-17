import { Composition } from 'remotion'
import { Demo } from './Demo.jsx'

// Długość i rozmiar filmu pochodzą z out/props.json (build-props.mjs), przekazanego przez --props.
export const Root = () => (
  <Composition
    id="Demo"
    component={Demo}
    width={1920}
    height={1080}
    fps={30}
    durationInFrames={300}
    defaultProps={{ fps: 30, width: 1920, height: 1080, frames: 300, scenes: [] }}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, props.frames), fps: props.fps, props })}
  />
)
