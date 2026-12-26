import React from 'react';

export default function ApprovalAction({ review, disabled, onApprove }) {
  if (review.approval) return <p>승인됨</p>;
  return <div className="approval-action">
    <button type="button" disabled={!review.can_approve || disabled} onClick={onApprove}>
      이 버전 승인하고 코드 생성 요청
    </button>
  </div>;
}
