import React from 'react';
import ReactMarkdown from 'react-markdown';

export default function Markdown({ children }) {
  return <div className="markdown"><ReactMarkdown skipHtml disallowedElements={['img']}>{children}</ReactMarkdown></div>;
}
