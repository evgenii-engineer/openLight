package llm

import (
	"bytes"
	"encoding/json"
	"strings"
)

// clarificationQuestionMaxChars caps the model's clarification question.
// Small models otherwise write two or three sentences, run into the
// classifier's num_predict limit mid-string and return invalid JSON.
const clarificationQuestionMaxChars = 100

// orderedProperties is a JSON-schema "properties" object that keeps its key
// order. Ollama's grammar makes the model emit fields in schema order, and a
// Go map would serialise them alphabetically: needs_clarification before
// skill, so the model decided to ask before it had picked anything.
type orderedProperties []orderedProperty

type orderedProperty struct {
	Key    string
	Schema any
}

func (p orderedProperties) MarshalJSON() ([]byte, error) {
	var b bytes.Buffer
	b.WriteByte('{')
	for i, prop := range p {
		if i > 0 {
			b.WriteByte(',')
		}
		key, err := json.Marshal(prop.Key)
		if err != nil {
			return nil, err
		}
		value, err := json.Marshal(prop.Schema)
		if err != nil {
			return nil, err
		}
		b.Write(key)
		b.WriteByte(':')
		b.Write(value)
	}
	b.WriteByte('}')
	return b.Bytes(), nil
}

func clarificationQuestionSchema() map[string]any {
	return map[string]any{"type": "string", "maxLength": clarificationQuestionMaxChars}
}

func routeResponseSchema(allowedGroups []string) map[string]any {
	intentEnum := []string{"chat", "unknown"}
	for _, group := range allowedGroups {
		if strings.TrimSpace(group) == "" {
			continue
		}
		intentEnum = append(intentEnum, group)
	}

	return map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		// confidence before intent is the order the classifier was tuned
		// with (what the old alphabetical map produced); putting intent
		// first measurably hurt qwen2.5 on plain chat requests.
		"properties": orderedProperties{
			{"confidence", map[string]any{"type": "number", "minimum": 0, "maximum": 1}},
			{"intent", map[string]any{"type": "string", "enum": intentEnum}},
			{"needs_clarification", map[string]any{"type": "boolean"}},
			{"clarification_question", clarificationQuestionSchema()},
		},
		"required": []string{
			"confidence",
			"intent",
			"needs_clarification",
		},
	}
}

func skillResponseSchema(allowedSkills []string, allowedServices []string, allowedRuntimes []string) map[string]any {
	skillEnum := append([]string{""}, nonEmptyUniqueStrings(allowedSkills)...)
	argumentProperties := skillArgumentProperties(allowedSkills, allowedServices, allowedRuntimes)

	return map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		"properties": orderedProperties{
			{"skill", map[string]any{"type": "string", "enum": skillEnum}},
			{"arguments", map[string]any{
				"type":                 "object",
				"additionalProperties": false,
				"properties":           argumentProperties,
			}},
			{"needs_clarification", map[string]any{"type": "boolean"}},
			{"clarification_question", clarificationQuestionSchema()},
		},
		// arguments is required so the grammar emits it before
		// needs_clarification: llama.cpp orders required fields first.
		"required": []string{
			"skill",
			"arguments",
			"needs_clarification",
		},
	}
}

func skillArgumentProperties(allowedSkills []string, allowedServices []string, allowedRuntimes []string) map[string]any {
	properties := make(map[string]any)
	for _, key := range allowedArgumentKeysForSkills(allowedSkills) {
		switch key {
		case "service":
			properties[key] = stringSchemaWithAllowedValues(allowedServices)
		case "runtime":
			properties[key] = stringSchemaWithAllowedValues(allowedRuntimes)
		default:
			properties[key] = map[string]any{"type": "string"}
		}
	}
	return properties
}

func summaryResponseSchema() map[string]any {
	return map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		"properties": map[string]any{
			"summary": map[string]any{
				"type": "string",
			},
		},
		"required": []string{"summary"},
	}
}

func groupKeys(groups []GroupOption) []string {
	result := make([]string, 0, len(groups))
	for _, group := range groups {
		if strings.TrimSpace(group.Key) == "" {
			continue
		}
		result = append(result, group.Key)
	}
	return result
}

func stringSchemaWithAllowedValues(values []string) map[string]any {
	result := map[string]any{
		"type": "string",
	}

	enum := append([]string{""}, nonEmptyUniqueStrings(values)...)
	if len(enum) > 1 {
		result["enum"] = enum
	}

	return result
}

func nonEmptyUniqueStrings(values []string) []string {
	if len(values) == 0 {
		return nil
	}

	result := make([]string, 0, len(values))
	seen := make(map[string]struct{}, len(values))
	for _, value := range values {
		trimmed := strings.TrimSpace(value)
		if trimmed == "" {
			continue
		}
		if _, ok := seen[trimmed]; ok {
			continue
		}
		seen[trimmed] = struct{}{}
		result = append(result, trimmed)
	}
	return result
}
