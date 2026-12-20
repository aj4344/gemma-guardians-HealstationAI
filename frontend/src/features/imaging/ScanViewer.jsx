import { useEffect, useState } from 'react'
import { exportUrl, sliceUrl } from '../../api/v2.js'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { Caption, Controls, DownloadLink, Frame, StepButton, ViewerCard, ViewerHeading, WindowButton, WindowRow } from './styles.js'
import { AssistNotes, AssistPending } from './AssistNotes.jsx'
import { useImaging } from './useImaging.js'

const fill = (text, values) => Object.entries(values).reduce((out, [key, value]) => out.replace(`{${key}}`, value), text)

function Series({ assist, caseId, series, t }) {
  const [index, setIndex] = useState(0)
  const [preset, setPreset] = useState(series.default_preset)
  const total = series.slices.length
  const slice = series.slices[Math.min(index, total - 1)]

  // A new set of images starts at the first one.
  useEffect(() => {
    setIndex(0)
    setPreset(series.default_preset)
  }, [series.series_id, series.default_preset])

  const move = (step) => setIndex((current) => Math.max(0, Math.min(total - 1, current + step)))
  const windowName = preset ? t[`window_${preset}`] : ''

  return (
    <ViewerCard data-testid="scan-series">
      <ViewerHeading>
        {fill(t.scan_series, {
          n: 1 + Number(series.series_id.split('-').pop()),
          modality: series.modality,
          count: series.images_in_series,
          shown: total,
        })}
      </ViewerHeading>

      <Frame>
        {/* Not lazy: this is the one picture the worker came to see, and one slice is loaded at a time. */}
        <img
          decoding="async"
          src={sliceUrl(caseId, series.series_id, slice.n, preset)}
          alt={fill(t.scan_alt, { n: slice.n + 1, total, window: windowName })}
        />
      </Frame>

      {total > 1 && (
        <Controls>
          <StepButton type="button" onClick={() => move(-1)} disabled={index === 0} aria-label={t.scan_previous}>
            ‹
          </StepButton>
          <input
            type="range"
            min={0}
            max={total - 1}
            value={index}
            onChange={(event) => setIndex(Number(event.target.value))}
            aria-label={t.scan_slider}
            aria-valuetext={fill(t.scan_image_of, { n: index + 1, total })}
          />
          <StepButton type="button" onClick={() => move(1)} disabled={index === total - 1} aria-label={t.scan_next}>
            ›
          </StepButton>
        </Controls>
      )}
      <Caption role="status" aria-live="polite">
        {fill(t.scan_image_of, { n: index + 1, total })}
      </Caption>

      {series.presets.length > 1 && (
        <WindowRow role="group" aria-label={t.scan_window}>
          <span>{t.scan_window}:</span>
          {series.presets.map((name) => (
            <WindowButton key={name} type="button" $active={name === preset} aria-pressed={name === preset} onClick={() => setPreset(name)}>
              {t[`window_${name}`]}
            </WindowButton>
          ))}
        </WindowRow>
      )}

      {slice.may_contain_identifying_text && <Caption $warn role="alert">{t.scan_flagged}</Caption>}
      {series.flagged_images > 0 && <Caption $warn>{fill(t.scan_flagged_count, { count: series.flagged_images })}</Caption>}

      <AssistNotes assist={assist} source={`dicom:${series.series_id}`} />

      {series.exportable_images > 0 && (
        <DownloadLink href={exportUrl(caseId, series.series_id)} download>
          {t.scan_export}
        </DownloadLink>
      )}
    </ViewerCard>
  )
}

// De-identified CT / X-ray images of this visit with window presets and scrolling (IMGX-06). Everything shown has
// been de-identified on the server; nothing is cached or stored in the browser.
export function ScanViewer({ assist, caseId, language, scanKey, t }) {
  const series = useImaging({ caseId, scanKey, language })
  if (!series.length) return null
  return (
    <Section>
      <SectionTitle>{t.scan_title}</SectionTitle>
      <SectionDesc>{t.scan_desc}</SectionDesc>
      <AssistPending assist={assist} t={t} />
      {series.map((entry) => (
        <Series key={entry.series_id} assist={assist} caseId={caseId} series={entry} t={t} />
      ))}
    </Section>
  )
}
