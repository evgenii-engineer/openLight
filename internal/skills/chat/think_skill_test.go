package chat

import (
	"context"
	"testing"

	"openlight/internal/llm"
	"openlight/internal/skills"
)

// optionStubProvider records the per-call options a skill asks for.
type optionStubProvider struct {
	stubProvider
	opts llm.ChatOptions
}

func (s *optionStubProvider) ChatWithOptions(ctx context.Context, messages []llm.ChatMessage, opts llm.ChatOptions) (string, error) {
	s.opts = opts
	return s.Chat(ctx, messages)
}

func TestThinkSkillRequestsReasoningBudget(t *testing.T) {
	provider := &optionStubProvider{stubProvider: stubProvider{reply: "answer"}}
	skill := NewThinkSkill(provider, stubHistoryStore{}, Options{})

	result, err := skill.Execute(context.Background(), skills.Input{RawText: "/think why is the sky blue", ChatID: 1})
	if err != nil {
		t.Fatalf("Execute: %v", err)
	}
	if result.Text != "answer" {
		t.Fatalf("unexpected reply %q", result.Text)
	}
	// The thinking trace counts against num_predict; the 64-token chat
	// default leaves nothing for the answer.
	if provider.opts.NumPredict < 512 {
		t.Fatalf("think skill asked for num_predict=%d, want a reasoning-sized budget", provider.opts.NumPredict)
	}
}
