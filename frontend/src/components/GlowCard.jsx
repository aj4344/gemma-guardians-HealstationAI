import React from 'react';

const GlowCard = ({ children, className = '' }) => {
  return (
    <div className={`glow-card ${className}`}>
      <b></b>
      <div className="content">
        {children}
      </div>
    </div>
  );
};

export default GlowCard;
