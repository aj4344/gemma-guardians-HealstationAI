import { FaUpload, FaFilePdf } from 'react-icons/fa'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { FileCard, FileGrid, FileInfo, FileName, FilePreview, FileSize, RemoveButton, UploadArea, UploadZone } from './styles.js'
import { Status } from '../intake/styles.js'

export function FileUpload({ filePreviews, handleFileUpload, medicalFiles, removeFile, t, theme }) {
  return (
    <Section>
      <SectionTitle>{t.step2_title}</SectionTitle>
      <SectionDesc>{t.step2_desc}</SectionDesc>

      <UploadArea>
        <UploadZone>
          <input
            type="file"
            accept="image/*,application/pdf"
            multiple
            onChange={handleFileUpload}
            id="file-upload"
            disabled={medicalFiles.length >= 8}
          />
          <label htmlFor="file-upload">
            <FaUpload size={32} />
            <span>{t.upload_medical_files}</span>
            <small>{medicalFiles.length}/8 files</small>
          </label>
        </UploadZone>

        <Status>
          {medicalFiles.length === 0 ? (
            <span style={{color: theme.textSecondary}}>📷 {t.files_optional}</span>
          ) : (
            <span style={{color: theme.success}}>✅ {medicalFiles.length} {t.files_uploaded}</span>
          )}
        </Status>
      </UploadArea>

      {filePreviews.length > 0 && (
        <FileGrid>
          {filePreviews.map((preview, index) => (
            <FileCard key={index}>
              <FilePreview>
                {preview.type === 'image' ? (
                  <img src={preview.url} alt={`File ${index + 1}`} />
                ) : (
                  <FaFilePdf size={32} color="#dc3545" />
                )}
              </FilePreview>
              <FileInfo>
                <FileName>{preview.name}</FileName>
                <FileSize>{preview.size}</FileSize>
              </FileInfo>
              <RemoveButton onClick={() => removeFile(index)}>
                ×
              </RemoveButton>
            </FileCard>
          ))}
        </FileGrid>
      )}
    </Section>
  );
}
