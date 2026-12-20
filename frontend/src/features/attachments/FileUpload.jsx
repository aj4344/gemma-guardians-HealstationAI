import { FaUpload, FaFilePdf, FaCamera, FaRedo, FaXRay } from 'react-icons/fa'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { FileCard, FileGrid, FileInfo, FileName, FilePreview, FileSize, RemoveButton, UploadArea, UploadZone } from './styles.js'
import { FileProblem, FileStatus, RetryButton } from './status.styles.js'
import { Status } from '../intake/styles.js'
import { AssistNotes } from '../imaging/AssistNotes.jsx'
import { MAX_FILES } from './useAttachments.js'

const STAGE_LABEL = {
  RECEIVING: 'upload_stage_uploading',
  QUARANTINED: 'upload_stage_validating',
  VALIDATING: 'upload_stage_validating',
  SANITIZING: 'upload_stage_sanitizing',
  EXTRACTING: 'upload_stage_extracting',
}

const statusText = (item, t) => {
  if (item.state === 'uploading') return `${t.upload_stage_uploading} ${Math.round((item.progress || 0) * 100)}%`
  if (item.state === 'processing') return t[STAGE_LABEL[item.stage] || 'upload_stage_validating']
  if (item.state === 'ready') return `✅ ${t.upload_ready}`
  if (item.state === 'rejected') return `⛔ ${t.upload_rejected}`
  return `⚠️ ${t.upload_failed}`
}

export function FileUpload({ addFiles, assist, items, readyCount, removeItem, retryItem, t, theme }) {
  const full = items.length >= MAX_FILES
  const pick = (event) => {
    addFiles(event.target.files)
    event.target.value = '' // the same file can be picked again after it was removed
  }

  return (
    <Section>
      <SectionTitle>{t.step2_title}</SectionTitle>
      <SectionDesc>{t.step2_desc}</SectionDesc>

      <UploadArea>
        <UploadZone>
          <input
            type="file"
            accept="image/*,application/pdf,application/dicom,application/zip,.dcm,.dicom,.zip"
            multiple
            onChange={pick}
            id="file-upload"
            disabled={full}
          />
          <label htmlFor="file-upload">
            <FaUpload size={32} />
            <span>{t.upload_medical_files}</span>
            <small>{t.upload_kinds_hint}</small>
            <small>{t.files_count.replace('{count}', items.length).replace('{max}', MAX_FILES)}</small>
          </label>
        </UploadZone>

        <UploadZone>
          {/* On a phone or tablet this opens the camera directly. */}
          <input type="file" accept="image/*" capture="environment" onChange={pick} id="camera-capture" disabled={full} />
          <label htmlFor="camera-capture">
            <FaCamera size={32} />
            <span>{t.take_photo}</span>
          </label>
        </UploadZone>

        <Status>
          {items.length === 0 ? (
            <span style={{color: theme.textSecondary}}>📷 {t.files_optional}</span>
          ) : (
            <span style={{color: theme.success}}>✅ {readyCount}/{items.length} {t.files_uploaded}</span>
          )}
        </Status>
      </UploadArea>

      {items.length > 0 && <FileProblem as="p" $info>{assist?.enabled ? t.files_assisted : t.files_not_analysed}</FileProblem>}

      {items.length > 0 && (
        <FileGrid>
          {items.map((item) => (
            <FileCard key={item.id} data-state={item.state}>
              <FilePreview>
                {item.previewUrl ? (
                  <img src={item.previewUrl} alt="" loading="lazy" decoding="async" />
                ) : item.isScan ? (
                  <FaXRay size={32} color="#2563eb" />
                ) : (
                  <FaFilePdf size={32} color="#dc3545" />
                )}
              </FilePreview>
              <FileInfo>
                <FileName>{item.name}</FileName>
                <FileSize>{item.size}</FileSize>
                <FileStatus $state={item.state} role="status">{statusText(item, t)}</FileStatus>
                {item.state === 'ready' && item.advice?.length > 0 && (
                  <FileProblem as="p" $advice role="status" data-testid="photo-advice">{item.advice.join(' ')}</FileProblem>
                )}
                {item.state === 'ready' && <AssistNotes assist={assist} source={`image:${item.attachmentId}`} />}
                {(item.state === 'rejected' || item.state === 'failed') && item.message && (
                  <FileProblem role="alert">{item.message}</FileProblem>
                )}
                {(item.state === 'failed' || item.state === 'rejected') && (
                  <RetryButton onClick={() => retryItem(item.id)}>
                    <FaRedo /> {t.retry}
                  </RetryButton>
                )}
              </FileInfo>
              <RemoveButton onClick={() => removeItem(item.id)} aria-label={`${t.remove_file}: ${item.name}`}>
                ×
              </RemoveButton>
            </FileCard>
          ))}
        </FileGrid>
      )}
    </Section>
  );
}
