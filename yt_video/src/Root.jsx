import React from 'react';
import { Composition } from 'remotion';
import { EpisodeVideoV3 } from './EpisodeVideoV3';

export const RemotionRoot = () => {
  return (
    <Composition
      id="EpisodeV3"
      component={EpisodeVideoV3}
      durationInFrames={29762}
      fps={15}
      width={1920}
      height={1080}
    />
  );
};
