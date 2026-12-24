import { createContext, useContext, useState, useEffect, useCallback } from 'react';

const InstitutionContext = createContext(null);

/**
 * Tracks the user's selected campus during onboarding.
 * Email verification status is NEVER persisted or trusted in localStorage —
 * verification is strictly proven by the backend via short-lived server-side tokens.
 */
export function InstitutionProvider({ children }) {
  const [selectedInstitution, setSelectedInstitution] = useState(null);

  useEffect(() => {
    const saved = localStorage.getItem('athena_institution');
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        // Support both legacy { institution, verified } and plain institution objects
        const inst = parsed?.institution || (parsed?.id ? parsed : null);
        if (inst) {
          setSelectedInstitution(inst);
        }
      } catch {
        localStorage.removeItem('athena_institution');
      }
    }
  }, []);

  const selectInstitution = useCallback((institution) => {
    setSelectedInstitution(institution);
    localStorage.setItem(
      'athena_institution',
      JSON.stringify({ institution })
    );
  }, []);

  const clearInstitution = useCallback(() => {
    setSelectedInstitution(null);
    localStorage.removeItem('athena_institution');
  }, []);

  const value = {
    selectedInstitution,
    selectInstitution,
    clearInstitution,
  };

  return (
    <InstitutionContext.Provider value={value}>
      {children}
    </InstitutionContext.Provider>
  );
}

export function useInstitution() {
  const context = useContext(InstitutionContext);
  if (!context) {
    throw new Error('useInstitution must be used within an InstitutionProvider');
  }
  return context;
}
