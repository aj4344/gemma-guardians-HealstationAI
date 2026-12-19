// Where a reason came from, in the worker's language: what they typed or said, the vitals, or a page of a
// report (FUS-03). Unknown sources are shown as they are rather than hidden.
export function sourceLabel(source, t) {
  if (source.startsWith('report:')) return t.source_report.replace('{page}', source.split(':p').pop())
  if (source.startsWith('image:') || source.startsWith('dicom:')) return t.source_picture
  return t[`source_${source}`] || source
}
