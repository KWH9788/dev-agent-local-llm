import React from 'react';

export default function ApprovalAction({ version, review, confirmed, disabled, editing, onConfirm, onApprove }) {
  const unavailable = !review.can_approve || disabled || editing;
  return <div className="approval-action">
    {editing ? <p className="muted">편집을 저장하거나 닫은 뒤 승인할 문서 버전을 확인해 주세요.</p>
      : !review.can_approve && !review.approval && <p className="muted">위 보완 항목을 해결하면 승인할 수 있습니다. 미정 사항은 인터뷰에서 답한 뒤 새 초안을 생성하거나, 확인한 내용을 ‘이 버전 편집’으로 보완해 저장하세요.</p>}
    <label className="check-label"><input type="checkbox" checked={confirmed} disabled={unavailable} onChange={event => onConfirm(event.target.checked)} />
      고객 역할의 운영자로서 v{version}의 요구사항·권한·정상·예외·권한 시나리오와 기대 결과를 검토했으며 미정 사항 없이 이 버전을 승인합니다.</label>
    <button type="button" disabled={!confirmed || unavailable} onClick={onApprove}>{review.approval ? `v${version} 승인됨` : '이 버전 승인하고 코드 생성 요청'}</button>
    <p className="muted">초기 운영자의 확인을 기록합니다. 사용자 계정 인증은 후속 단계입니다.</p>
  </div>;
}
