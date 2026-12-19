import { useState } from 'react'

export function useFileSelection(t) {
  const [medicalFiles, setMedicalFiles] = useState([]);
  const [filePreviews, setFilePreviews] = useState([]);

  // File Upload
  const handleFileUpload = (e) => {
    const files = Array.from(e.target.files);
    const maxFiles = 8;
    
    if (medicalFiles.length + files.length > maxFiles) {
      alert(t.max_files_reached);
      return;
    }
    
    const validFiles = files.filter(file => {
      return file.type.startsWith('image/') || file.type === 'application/pdf';
    });
    
    if (validFiles.length !== files.length) {
      alert('Please select only image files (JPG, PNG) or PDF files.');
      return;
    }
    
    setMedicalFiles(prev => [...prev, ...validFiles]);
    
    // Generate previews
    validFiles.forEach((file) => {
      if (file.type.startsWith('image/')) {
        const reader = new FileReader();
        reader.onload = () => {
          setFilePreviews(prev => [...prev, {
            type: 'image',
            name: file.name,
            url: reader.result,
            size: (file.size / 1024 / 1024).toFixed(2) + ' MB'
          }]);
        };
        reader.readAsDataURL(file);
      } else {
        setFilePreviews(prev => [...prev, {
          type: 'pdf',
          name: file.name,
          size: (file.size / 1024 / 1024).toFixed(2) + ' MB'
        }]);
      }
    });
  };

  const removeFile = (index) => {
    setMedicalFiles(prev => prev.filter((_, i) => i !== index));
    setFilePreviews(prev => prev.filter((_, i) => i !== index));
  };

  const reset = () => {
    setMedicalFiles([]);
    setFilePreviews([]);
  };

  return { medicalFiles, filePreviews, handleFileUpload, removeFile, reset };
}
