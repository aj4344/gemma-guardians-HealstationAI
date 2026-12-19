import { useRef, useState, useEffect } from 'react'
import { openExternal } from '../../config'
import { FaPause, FaPlay, FaTachometerAlt } from 'react-icons/fa'
import { AudioContainer, Controls, ErrorDisplay, PlayButton, Progress, ProgressBar, SpeedButton, SpeedControl, SpeedMenu, SpeedOption, TimeDisplay } from './AudioPlayer.styles.js'

// Enhanced Audio Player Component - Simplified and Robust
export const AudioPlayer = ({ audioUrl, autoPlay = false }) => {
  const audioRef = useRef(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);
  const [showSpeedMenu, setShowSpeedMenu] = useState(false);
  const [audioError, setAudioError] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  const speedOptions = [0.5, 0.75, 1, 1.25, 1.5, 2];

  // Close speed menu when clicking outside
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (showSpeedMenu && !event.target.closest('[data-speed-control]')) {
        setShowSpeedMenu(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [showSpeedMenu]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !audioUrl) return;

    setIsLoading(true);
    setAudioError(null);

    const updateTime = () => setCurrentTime(audio.currentTime);
    const updateDuration = () => {
      if (audio.duration && !isNaN(audio.duration)) {
        setDuration(audio.duration);
        setIsLoading(false);
        console.log(`🎵 Audio ready - Duration: ${audio.duration.toFixed(1)}s`);
      }
    };
    const handleEnded = () => {
      setIsPlaying(false);
      setCurrentTime(0);
    };
    const handleError = (e) => {
      console.error('🎵 Audio loading error:', e);
      const errorMsg = audio.error ? 
        `Audio error: ${audio.error.code} - ${audio.error.message}` : 
        'Failed to load audio file';
      setAudioError(errorMsg);
      setIsLoading(false);
      setIsPlaying(false);
    };
    const handleCanPlay = () => {
      setIsLoading(false);
      setAudioError(null);
      console.log('🎵 Audio can play');
    };

    // Add event listeners
    audio.addEventListener('timeupdate', updateTime);
    audio.addEventListener('loadedmetadata', updateDuration);
    audio.addEventListener('ended', handleEnded);
    audio.addEventListener('error', handleError);
    audio.addEventListener('canplay', handleCanPlay);

    // Enhanced loading with retry mechanism
    const loadAudio = async (retryCount = 0) => {
      try {
        console.log(`🎵 Loading audio attempt ${retryCount + 1}: ${audioUrl}`);
        
        // Add cache-busting parameter to ensure fresh request
        const urlWithCacheBust = `${audioUrl}${audioUrl.includes('?') ? '&' : '?'}t=${Date.now()}`;
        audio.src = urlWithCacheBust;
        
        // Wait for the audio to load
        await new Promise((resolve, reject) => {
          const loadTimeout = setTimeout(() => {
            reject(new Error('Audio load timeout'));
          }, 15000); // 15 second timeout
          
          const onLoad = () => {
            clearTimeout(loadTimeout);
            audio.removeEventListener('canplaythrough', onLoad);
            audio.removeEventListener('error', onError);
            resolve();
          };
          
          const onError = (e) => {
            clearTimeout(loadTimeout);
            audio.removeEventListener('canplaythrough', onLoad);
            audio.removeEventListener('error', onError);
            reject(e);
          };
          
          audio.addEventListener('canplaythrough', onLoad);
          audio.addEventListener('error', onError);
          audio.load();
        });
        
        console.log('🎵 Audio loaded successfully');
        
        // Auto-play with improved timing
        if (autoPlay) {
          await attemptAutoPlay();
        }
        
      } catch (error) {
        console.error(`🎵 Audio load attempt ${retryCount + 1} failed:`, error);
        
        if (retryCount < 2) { // Retry up to 3 times
          console.log(`🎵 Retrying audio load in 2 seconds...`);
          setTimeout(() => loadAudio(retryCount + 1), 2000);
        } else {
          setAudioError(`Failed to load audio after 3 attempts: ${error.message}`);
          setIsLoading(false);
        }
      }
    };

    const attemptAutoPlay = async () => {
      try {
        await audio.play();
        setIsPlaying(true);
        console.log('🎵 Autoplay successful!');
      } catch (error) {
        console.log('🎵 Autoplay failed (browser policy):', error.message);
        // Autoplay failure is normal due to browser policies
      }
    };

    // Start loading with initial delay to allow server processing
    setTimeout(() => loadAudio(), 1500);

    // Cleanup
    return () => {
      audio.removeEventListener('timeupdate', updateTime);
      audio.removeEventListener('loadedmetadata', updateDuration);
      audio.removeEventListener('ended', handleEnded);
      audio.removeEventListener('error', handleError);
      audio.removeEventListener('canplay', handleCanPlay);
    };
  }, [audioUrl, autoPlay]);

  const togglePlayPause = async () => {
    const audio = audioRef.current;
    if (!audio || audioError) return;

    try {
      if (isPlaying) {
        audio.pause();
        setIsPlaying(false);
        console.log('🎵 Audio paused');
      } else {
        // Reset if ended
        if (audio.ended) {
          audio.currentTime = 0;
        }
        
        await audio.play();
        setIsPlaying(true);
        console.log('🎵 Audio playing');
      }
    } catch (error) {
      console.error('🎵 Play/pause failed:', error);
      setIsPlaying(false);
      
      if (error.name === 'NotAllowedError') {
        alert('Audio playback blocked by browser. Please click play again.');
      } else {
        alert(`Audio playback failed: ${error.message}`);
      }
    }
  };

  const handleSeek = (e) => {
    const audio = audioRef.current;
    if (!audio || !duration || audioError) return;
    
    const rect = e.currentTarget.getBoundingClientRect();
    const percent = (e.clientX - rect.left) / rect.width;
    audio.currentTime = percent * duration;
  };

  const changeSpeed = (speed) => {
    const audio = audioRef.current;
    if (!audio || audioError) return;
    
    try {
      audio.playbackRate = speed;
      setPlaybackSpeed(speed);
      setShowSpeedMenu(false);
      console.log(`🎵 Playback speed changed to: ${speed}x`);
    } catch (error) {
      console.error('🎵 Speed change failed:', error);
    }
  };

  const formatTime = (seconds) => {
    if (!seconds || isNaN(seconds)) return '0:00';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs.toString().padStart(2, '0')}`;
  };

  return (
    <AudioContainer>
      <audio 
        ref={audioRef} 
        preload="metadata" 
        style={{ display: 'none' }}
        crossOrigin="anonymous"
      />
      
      {/* Error Display */}
      {audioError && (
        <ErrorDisplay>
          ❌ Audio Error: {audioError}
          <button 
            onClick={() => {
              setAudioError(null);
              setIsLoading(true);
              // Retry loading the audio
              if (audioRef.current && audioUrl) {
                audioRef.current.src = audioUrl + '?retry=' + Date.now();
                audioRef.current.load();
              }
            }}
            style={{
              marginLeft: '10px',
              background: '#f56565',
              color: 'white',
              border: 'none',
              padding: '4px 8px',
              borderRadius: '4px',
              fontSize: '12px',
              cursor: 'pointer'
            }}
          >
            🔄 Retry
          </button>
          <button 
            onClick={() => {
              if (audioUrl) {
                openExternal(audioUrl);
              }
            }}
            style={{
              marginLeft: '5px',
              background: '#4299e1',
              color: 'white',
              border: 'none',
              padding: '4px 8px',
              borderRadius: '4px',
              fontSize: '12px',
              cursor: 'pointer'
            }}
          >
            🔗 Test URL
          </button>
        </ErrorDisplay>
      )}
      
      {/* Loading Indicator */}
      {isLoading && !audioError && (
        <div style={{ padding: '10px', textAlign: 'center', color: '#666' }}>
          🔄 Loading audio...
        </div>
      )}
      
      {/* Audio Controls */}
      <Controls>
        <PlayButton 
          onClick={togglePlayPause} 
          disabled={!audioUrl || isLoading || audioError}
          title={
            audioError ? `Error: ${audioError}` :
            isLoading ? 'Loading...' :
            isPlaying ? 'Pause' : 'Play'
          }
        >
          {isLoading ? '⏳' : isPlaying ? <FaPause /> : <FaPlay />}
        </PlayButton>

        <ProgressBar onClick={handleSeek} disabled={!duration || audioError}>
          <Progress style={{ width: `${duration ? (currentTime / duration) * 100 : 0}%` }} />
        </ProgressBar>

        <TimeDisplay>
          {formatTime(currentTime)} / {formatTime(duration)}
        </TimeDisplay>

        <SpeedControl data-speed-control>
          <SpeedButton onClick={() => setShowSpeedMenu(!showSpeedMenu)} disabled={audioError}>
            <FaTachometerAlt />
            <span>{playbackSpeed}x</span>
          </SpeedButton>
          
          {showSpeedMenu && (
            <SpeedMenu>
              {speedOptions.map(speed => (
                <SpeedOption 
                  key={speed}
                  onClick={() => changeSpeed(speed)}
                  $active={speed === playbackSpeed}
                >
                  {speed}x
                </SpeedOption>
              ))}
            </SpeedMenu>
          )}
        </SpeedControl>
      </Controls>
    </AudioContainer>
  );
};
