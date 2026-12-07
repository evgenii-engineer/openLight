package memory

import (
	"bytes"
	"context"
	"encoding/json"
	"testing"
)

type structuredStub struct {
	schema json.RawMessage
	plain  bool
}

func (s *structuredStub) Chat(context.Context, []ChatMessage) (string, error) {
	s.plain = true
	return `{"topic":"t","summary":"s","facts":[],"decisions":[]}`, nil
}

func (s *structuredStub) ChatStructured(_ context.Context, _ []ChatMessage, schema json.RawMessage) (string, error) {
	s.schema = schema
	return `{"topic":"t","summary":"s","facts":[],"decisions":[]}`, nil
}

func TestDistillHoldsTheAnswerToTheSchema(t *testing.T) {
	stub := &structuredStub{}
	if _, err := Distill(context.Background(), stub, "", "user: the NAS has 4 TB\nassistant: noted"); err != nil {
		t.Fatalf("distill: %v", err)
	}
	if stub.plain || len(stub.schema) == 0 {
		t.Fatalf("Distill used plain Chat (plain=%v, schema=%d bytes)", stub.plain, len(stub.schema))
	}
}

func TestDistillSchemaIsValidAndOrdered(t *testing.T) {
	var parsed struct {
		Properties json.RawMessage `json:"properties"`
		Required   []string        `json:"required"`
	}
	if err := json.Unmarshal(DistillSchema, &parsed); err != nil {
		t.Fatalf("schema is not valid JSON: %v", err)
	}
	// The model writes fields in schema order; the summary has to come
	// before the facts drawn from it.
	dec := json.NewDecoder(bytes.NewReader(parsed.Properties))
	var keys []string
	_, _ = dec.Token()
	for dec.More() {
		tok, _ := dec.Token()
		keys = append(keys, tok.(string))
		var skip json.RawMessage
		_ = dec.Decode(&skip)
	}
	want := []string{"topic", "summary", "facts", "decisions"}
	if len(keys) != len(want) {
		t.Fatalf("properties = %v, want %v", keys, want)
	}
	for i := range want {
		if keys[i] != want[i] {
			t.Fatalf("properties = %v, want %v", keys, want)
		}
	}
	// An answer that matches the schema must parse into a distillation.
	d, err := ParseDistillation(`{"topic":"nas","summary":"The NAS has 4 TB.","facts":[{"subject":"nas","predicate":"capacity","value":"4 TB","category":"hardware","confidence":0.9}],"decisions":[]}`)
	if err != nil || len(d.Facts) != 1 {
		t.Fatalf("parse = %+v, %v", d, err)
	}
}
