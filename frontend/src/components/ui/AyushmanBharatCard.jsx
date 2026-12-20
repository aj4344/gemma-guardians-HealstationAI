// AyushmanBharatCard.jsx - Ayushman Bharat (PM-JAY) Health Insurance Eligibility Checker
import React, { useId, useState } from 'react';

import { AnimatePresence } from 'framer-motion';
import { useDialog } from '../../lib/dialog.js';
import { FaTimes, FaHospital, FaCheckCircle, FaInfoCircle, FaQrcode, FaIdCard } from 'react-icons/fa';

import { Backdrop, ModalContainer, ModalHeader, TitleSection, TitleGroup, Title, Subtitle, CloseButton, Description, Form, FormGroup, Label, Input, Select, RadioGroup, RadioLabel, SubmitButton, ResultsContainer, ResultTitle, ResultMessage, HealthCard, CardHeader, CardTitle, CardBody, CardRow, BeneficiaryID, CoverageInfo, BenefitsList, BenefitItem, FindHospitalsButton } from './AyushmanBharatCard.styles.js';

// Glass Morphism Modal Backdrop


// Glass Morphism Modal Container


const AyushmanBharatCard = ({ onClose, translations }) => {
  const [formData, setFormData] = useState({
    name: '',
    age: '',
    state: '',
    income: '',
    areaType: ''
  });
  
  const [showResults, setShowResults] = useState(false);
  const [isEligible, setIsEligible] = useState(false);

  const t = translations || {};
  const dialog = useDialog(onClose);
  const field = useId(); // ties each label to its control (FE-05)

  const indianStates = [
    'Maharashtra', 'Karnataka', 'Tamil Nadu', 'Gujarat', 'Rajasthan',
    'Uttar Pradesh', 'Madhya Pradesh', 'Bihar', 'West Bengal', 'Andhra Pradesh',
    'Telangana', 'Kerala', 'Odisha', 'Punjab', 'Haryana', 'Delhi'
  ];

  const handleInputChange = (e) => {
    const { name, value } = e.target;
    setFormData(prev => ({
      ...prev,
      [name]: value
    }));
  };

  const checkEligibility = (e) => {
    e.preventDefault();
    const eligible = formData.income === 'below_2l' || formData.income === '2_5l';
    setIsEligible(eligible);
    setShowResults(true);
  };

  const generateBeneficiaryID = () => {
    const state = formData.state.substring(0, 2).toUpperCase();
    const random = Math.floor(Math.random() * 10000000).toString().padStart(7, '0');
    return `AB-${state}-2025-${random}`;
  };

  return (
    <AnimatePresence>
      <Backdrop
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
      >
        <ModalContainer
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          exit={{ scale: 0.9, opacity: 0 }}
          transition={{ duration: 0.3 }}
          ref={dialog}
          role="dialog"
          aria-modal="true"
          aria-labelledby="ayushman-title"
          tabIndex={-1}
          onClick={(e) => e.stopPropagation()}
        >
          <ModalHeader>
            <TitleSection>
              <FaHospital className="icon" />
              <TitleGroup>
                <Title id="ayushman-title">{t.ayushman_title || 'Ayushman Bharat - PM-JAY'}</Title>
                <Subtitle>{t.ayushman_subtitle || 'Pradhan Mantri Jan Arogya Yojana'}</Subtitle>
              </TitleGroup>
            </TitleSection>
            <CloseButton onClick={onClose} aria-label={t.close_label} title={t.close_label}>
              <FaTimes aria-hidden="true" />
            </CloseButton>
          </ModalHeader>

          <Description>
            {t.ayushman_desc || 'Free health insurance for economically vulnerable families covering ₹5 lakh per family per year'}
          </Description>

          {!showResults ? (
            <Form onSubmit={checkEligibility}>
              <FormGroup>
                <Label htmlFor={`${field}-name`}>{t.name_label || 'Full Name:'}</Label>
                <Input
                  id={`${field}-name`}
                  type="text"
                  name="name"
                  value={formData.name}
                  onChange={handleInputChange}
                  placeholder={t.ayushman_name_placeholder}
                  required
                />
              </FormGroup>

              <FormGroup>
                <Label htmlFor={`${field}-age`}>{t.age_label || 'Age:'}</Label>
                <Input
                  id={`${field}-age`}
                  type="number"
                  name="age"
                  value={formData.age}
                  onChange={handleInputChange}
                  placeholder={t.ayushman_age_placeholder}
                  min="1"
                  max="120"
                  required
                />
              </FormGroup>

              <FormGroup>
                <Label htmlFor={`${field}-state`}>{t.state_label || 'State:'}</Label>
                <Select
                  id={`${field}-state`}
                  name="state"
                  value={formData.state}
                  onChange={handleInputChange}
                  required
                >
                  <option value="">{t.ayushman_select_state}</option>
                  {indianStates.map(state => (
                    <option key={state} value={state}>{state}</option>
                  ))}
                </Select>
              </FormGroup>

              <FormGroup>
                <Label id={`${field}-income`}>{t.income_label || 'Annual Family Income:'}</Label>
                <RadioGroup role="radiogroup" aria-labelledby={`${field}-income`}>
                  <RadioLabel $checked={formData.income === 'below_2l'}>
                    <input
                      type="radio"
                      name="income"
                      value="below_2l"
                      checked={formData.income === 'below_2l'}
                      onChange={handleInputChange}
                      required
                    />
                    {t.income_below_2l || 'Below ₹2 Lakh'}
                  </RadioLabel>
                  <RadioLabel $checked={formData.income === '2_5l'}>
                    <input
                      type="radio"
                      name="income"
                      value="2_5l"
                      checked={formData.income === '2_5l'}
                      onChange={handleInputChange}
                    />
                    {t.income_2_5l || '₹2-5 Lakh'}
                  </RadioLabel>
                  <RadioLabel $checked={formData.income === 'above_5l'}>
                    <input
                      type="radio"
                      name="income"
                      value="above_5l"
                      checked={formData.income === 'above_5l'}
                      onChange={handleInputChange}
                    />
                    {t.income_above_5l || 'Above ₹5 Lakh'}
                  </RadioLabel>
                </RadioGroup>
              </FormGroup>

              <FormGroup>
                <Label id={`${field}-area`}>{t.area_label || 'Area Type:'}</Label>
                <RadioGroup role="radiogroup" aria-labelledby={`${field}-area`}>
                  <RadioLabel $checked={formData.areaType === 'rural'}>
                    <input
                      type="radio"
                      name="areaType"
                      value="rural"
                      checked={formData.areaType === 'rural'}
                      onChange={handleInputChange}
                      required
                    />
                    {t.rural || 'Rural'}
                  </RadioLabel>
                  <RadioLabel $checked={formData.areaType === 'urban'}>
                    <input
                      type="radio"
                      name="areaType"
                      value="urban"
                      checked={formData.areaType === 'urban'}
                      onChange={handleInputChange}
                    />
                    {t.urban || 'Urban'}
                  </RadioLabel>
                </RadioGroup>
              </FormGroup>

              <SubmitButton
                type="submit"
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
              >
                <FaCheckCircle /> {t.check_eligibility || 'Check Eligibility'}
              </SubmitButton>
            </Form>
          ) : (
            <ResultsContainer
              $eligible={isEligible}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5 }}
            >
              <ResultTitle $eligible={isEligible}>
                {isEligible ? (
                  <>
                    <FaCheckCircle /> {t.eligible_title || '✅ Congratulations! You may be eligible'}
                  </>
                ) : (
                  <>
                    <FaInfoCircle /> {t.not_eligible_title || 'ℹ️ Not Eligible Currently'}
                  </>
                )}
              </ResultTitle>

              <ResultMessage>
                {isEligible ? 
                  (t.eligible_message || 'Based on the information provided, you appear to qualify for Ayushman Bharat scheme.') :
                  (t.not_eligible_message || 'Based on income criteria, you may not qualify. Consider state-specific health schemes.')
                }
              </ResultMessage>

              {isEligible && (
                <>
                  <HealthCard
                    initial={{ rotateY: 90 }}
                    animate={{ rotateY: 0 }}
                    transition={{ duration: 0.6, delay: 0.2 }}
                  >
                    <CardHeader>
                      <div style={{fontSize: '2rem'}}><FaIdCard /></div>
                      <CardTitle>{t.ayushman_card_title}</CardTitle>
                    </CardHeader>
                    <CardBody>
                      <CardRow>
                        <strong>{t.ayushman_card_name}</strong>
                        {formData.name.toUpperCase()}
                      </CardRow>
                      <CardRow>
                        <strong>{t.ayushman_card_age}</strong>
                        {formData.age} {t.years_suffix}
                      </CardRow>
                      <CardRow>
                        <strong>{t.ayushman_card_state}</strong>
                        {formData.state}
                      </CardRow>
                      <BeneficiaryID>
                        <div style={{ fontSize: '0.7rem', opacity: 0.9, marginBottom: '0.25rem' }}>
                          {t.beneficiary_id || 'Sample Beneficiary ID:'}
                        </div>
                        {generateBeneficiaryID()}
                      </BeneficiaryID>
                    </CardBody>
                  </HealthCard>

                  <CoverageInfo>
                    {t.coverage_info || 'Coverage: ₹5,00,000 per family/year'}
                  </CoverageInfo>

                  <h4 style={{ marginTop: '1.5rem', marginBottom: '1rem', fontSize: '1.1rem' }}>
                    {t.benefits_title || 'Key Benefits:'}
                  </h4>
                  <BenefitsList>
                    <BenefitItem>
                      <FaCheckCircle />
                      {t.benefit_1 || 'Cashless treatment at empaneled hospitals'}
                    </BenefitItem>
                    <BenefitItem>
                      <FaCheckCircle />
                      {t.benefit_2 || 'Coverage for hospitalization expenses'}
                    </BenefitItem>
                    <BenefitItem>
                      <FaCheckCircle />
                      {t.benefit_3 || 'Pre and post-hospitalization expenses'}
                    </BenefitItem>
                    <BenefitItem>
                      <FaCheckCircle />
                      {t.benefit_4 || 'No cap on family size'}
                    </BenefitItem>
                  </BenefitsList>

                  <FindHospitalsButton
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                    onClick={() => alert('Hospital finder feature coming soon!')}
                  >
                    <FaHospital /> {t.find_hospitals || 'Find Empaneled Hospitals'}
                  </FindHospitalsButton>
                </>
              )}

              <SubmitButton
                style={{ marginTop: '1.5rem', background: 'rgba(255, 255, 255, 0.1)' }}
                onClick={() => {
                  setShowResults(false);
                  setFormData({
                    name: '',
                    age: '',
                    state: '',
                    income: '',
                    areaType: ''
                  });
                }}
              >
                {t.ayushman_check_again}
              </SubmitButton>
            </ResultsContainer>
          )}
        </ModalContainer>
      </Backdrop>
    </AnimatePresence>
  );
};

export default AyushmanBharatCard;
