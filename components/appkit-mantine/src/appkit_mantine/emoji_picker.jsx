import '@mantine/core/styles.css';
import '@mantine/emoji/styles.css';
import React from 'react';
import emojiMartData from '@emoji-mart/data';
import {
  EmojiPicker as MantineEmojiPicker,
  EmojiPickerInput as MantineEmojiPickerInput,
  EmojiPickerPopover as MantineEmojiPickerPopover,
  emojiMartAdapter,
} from '@mantine/emoji';

// The emoji-mart dataset is adapted once and shared by every picker, so pages
// do not have to ship emoji data through Reflex state.
let defaultData = null;
const getDefaultData = () => {
  if (!defaultData) {
    defaultData = emojiMartAdapter(emojiMartData);
  }
  return defaultData;
};

export function EmojiPicker({ data, ...props }) {
  return <MantineEmojiPicker {...props} data={data ?? getDefaultData()} />;
}

export function EmojiPickerInput({ data, ...props }) {
  return <MantineEmojiPickerInput {...props} data={data ?? getDefaultData()} />;
}

export function EmojiPickerPopover({ data, children, ...props }) {
  return (
    <MantineEmojiPickerPopover {...props} data={data ?? getDefaultData()}>
      {children}
    </MantineEmojiPickerPopover>
  );
}
