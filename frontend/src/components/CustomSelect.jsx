import React, { useState, useRef, useEffect } from 'react';
import { ChevronDown, Check } from 'lucide-react';

/**
 * CustomSelect provides an accessible, fully stylable dropdown selection
 * with transparent glass styling, rounded edge corners (including the popup menu),
 * and full compatibility with standard select props and <option> children.
 */
export const CustomSelect = ({
  options: propOptions,
  value,
  onChange,
  placeholder = 'Select option...',
  className = '',
  style = {},
  disabled = false,
  name = '',
  id = '',
  children,
  ...rest
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef(null);

  // Parse options from either `options` prop or React children <option>
  let normalizedOptions = [];
  if (propOptions && Array.isArray(propOptions)) {
    normalizedOptions = propOptions.map((opt) => {
      if (typeof opt === 'object' && opt !== null) {
        return {
          value: opt.value !== undefined ? opt.value : opt.id,
          label: opt.label !== undefined ? opt.label : (opt.name || opt.value || ''),
          disabled: !!opt.disabled,
        };
      }
      return { value: opt, label: String(opt), disabled: false };
    });
  } else if (children) {
    React.Children.forEach(children, (child) => {
      if (React.isValidElement(child)) {
        normalizedOptions.push({
          value: child.props.value !== undefined ? child.props.value : child.props.children,
          label: child.props.children,
          disabled: !!child.props.disabled,
        });
      }
    });
  }

  // Find currently selected item
  const selectedOption = normalizedOptions.find((opt) => String(opt.value) === String(value));

  // Close on outside click
  useEffect(() => {
    const handleClickOutside = (event) => {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    };

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen]);

  const handleSelect = (optVal, optDisabled) => {
    if (optDisabled || disabled) return;
    setIsOpen(false);
    if (onChange) {
      const syntheticEvent = {
        target: {
          value: optVal,
          name: name || id,
        },
      };
      onChange(syntheticEvent);
    }
  };

  const handleKeyDown = (e) => {
    if (disabled) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setIsOpen((prev) => !prev);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
      } else {
        const currIdx = normalizedOptions.findIndex((opt) => String(opt.value) === String(value));
        const nextIdx = (currIdx + 1) % normalizedOptions.length;
        handleSelect(normalizedOptions[nextIdx].value, normalizedOptions[nextIdx].disabled);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
      } else {
        const currIdx = normalizedOptions.findIndex((opt) => String(opt.value) === String(value));
        const prevIdx = (currIdx - 1 + normalizedOptions.length) % normalizedOptions.length;
        handleSelect(normalizedOptions[prevIdx].value, normalizedOptions[prevIdx].disabled);
      }
    }
  };

  return (
    <div
      ref={containerRef}
      className={`custom-select-container ${className}`}
      style={{
        position: 'relative',
        display: 'inline-block',
        width: '100%',
        ...style,
      }}
      {...rest}
    >
      {/* Trigger Button */}
      <div
        id={id}
        tabIndex={disabled ? -1 : 0}
        role="button"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        onClick={() => !disabled && setIsOpen((prev) => !prev)}
        onKeyDown={handleKeyDown}
        className={`custom-select-trigger ${disabled ? 'disabled' : ''} ${isOpen ? 'active' : ''}`}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.5rem',
          width: '100%',
          minHeight: '38px',
          padding: '0.45rem 0.85rem',
          backgroundColor: 'transparent',
          color: 'var(--text-main)',
          border: isOpen ? '1px solid var(--primary)' : '1px solid var(--border-card)',
          borderRadius: '8px',
          fontSize: '0.875rem',
          fontWeight: '500',
          cursor: disabled ? 'not-allowed' : 'pointer',
          outline: 'none',
          boxShadow: isOpen ? '0 0 0 3px rgba(26, 86, 219, 0.12)' : 'none',
          transition: 'border-color 0.15s ease, box-shadow 0.15s ease',
          opacity: disabled ? 0.6 : 1,
          userSelect: 'none',
        }}
      >
        <span
          style={{
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            color: selectedOption ? 'inherit' : 'var(--text-dim)',
          }}
        >
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown
          size={16}
          style={{
            flexShrink: 0,
            color: 'var(--primary)',
            transition: 'transform 0.2s ease',
            transform: isOpen ? 'rotate(180deg)' : 'rotate(0deg)',
          }}
        />
      </div>

      {/* Dropdown Options Menu */}
      {isOpen && (
        <div
          role="listbox"
          className="custom-select-dropdown"
          style={{
            position: 'absolute',
            top: 'calc(100% + 4px)',
            left: 0,
            width: '100%',
            minWidth: '180px',
            maxHeight: '260px',
            overflowY: 'auto',
            backgroundColor: 'rgba(255, 255, 255, 0.96)',
            backdropFilter: 'blur(10px)',
            WebkitBackdropFilter: 'blur(10px)',
            border: '1px solid var(--border-card)',
            borderRadius: '8px',
            boxShadow: '0 10px 25px -5px rgba(22, 45, 74, 0.15), 0 8px 10px -6px rgba(22, 45, 74, 0.1)',
            padding: '4px',
            zIndex: 1050,
            animation: 'fadeInScale 0.12s ease-out',
          }}
        >
          {normalizedOptions.length === 0 ? (
            <div
              style={{
                padding: '0.65rem 0.85rem',
                fontSize: '0.85rem',
                color: 'var(--text-dim)',
                textAlign: 'center',
              }}
            >
              No options available
            </div>
          ) : (
            normalizedOptions.map((opt) => {
              const isSelected = String(opt.value) === String(value);
              return (
                <div
                  key={String(opt.value)}
                  role="option"
                  aria-selected={isSelected}
                  onClick={() => handleSelect(opt.value, opt.disabled)}
                  className={`custom-select-option ${isSelected ? 'selected' : ''} ${opt.disabled ? 'disabled' : ''}`}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '0.5rem',
                    padding: '0.5rem 0.75rem',
                    borderRadius: '6px',
                    fontSize: '0.85rem',
                    fontWeight: isSelected ? '600' : '400',
                    color: isSelected ? 'var(--primary)' : 'var(--text-main)',
                    backgroundColor: isSelected ? 'rgba(26, 86, 219, 0.08)' : 'transparent',
                    cursor: opt.disabled ? 'not-allowed' : 'pointer',
                    opacity: opt.disabled ? 0.5 : 1,
                    transition: 'background-color 0.12s ease, color 0.12s ease',
                    marginBottom: '2px',
                    userSelect: 'none',
                  }}
                  onMouseEnter={(e) => {
                    if (!opt.disabled && !isSelected) {
                      e.currentTarget.style.backgroundColor = 'rgba(26, 86, 219, 0.05)';
                    }
                  }}
                  onMouseLeave={(e) => {
                    if (!isSelected) {
                      e.currentTarget.style.backgroundColor = 'transparent';
                    }
                  }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {opt.label}
                  </span>
                  {isSelected && <Check size={14} style={{ color: 'var(--primary)', flexShrink: 0 }} />}
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
export default CustomSelect;
