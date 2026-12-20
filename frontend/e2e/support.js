// Shared by the specs: the patient's agreement (PRIV-05) is ticked once the notice has been read to them.
export const agree = (page) =>
  page.getByRole('checkbox', { name: /read this notice|मैंने यह सूचना|मी ही सूचना/ }).check()
