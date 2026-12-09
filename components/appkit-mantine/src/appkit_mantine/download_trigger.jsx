import React from 'react';
import { Button, DownloadTrigger } from '@mantine/core';

// Mantine DownloadTrigger takes a render function as children, which Reflex
// cannot express. This wrapper renders a Mantine Button wired to `download`
// and forwards the Reflex children as the button label.
export function DownloadButton({
  data,
  fileName,
  mimeType,
  onDownloadComplete,
  onError,
  onClick,
  children,
  ...buttonProps
}) {
  const handleError = (error) => {
    if (onError) {
      onError(String((error && error.message) || error));
    }
  };

  return (
    <DownloadTrigger
      data={data ?? ''}
      fileName={fileName}
      mimeType={mimeType}
      onDownloadComplete={onDownloadComplete}
      onError={handleError}
    >
      {({ download, loading }) => (
        <Button
          {...buttonProps}
          loading={loading || buttonProps.loading}
          onClick={(event) => {
            download();
            if (onClick) onClick(event);
          }}
        >
          {children}
        </Button>
      )}
    </DownloadTrigger>
  );
}
