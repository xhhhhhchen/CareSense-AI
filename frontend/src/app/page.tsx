'use client';

import React, { useState, useEffect, useRef } from 'react';
import styles from './page.module.css';

interface Interview {
  id: string;
  filename: string;
  status: string;
  summary?: string;
  created_at: string;
}

interface InterviewDetail {
  id: string;
  filename: string;
  status: string;
  transcript: string | null;
  summary: string | null;
  key_takeaways: string[];
}

interface SearchResult {
  text: string;
  chunk_index: number;
  filename: string;
  interview_id: string;
  score: number;
}

interface ChatMessage {
  sender: 'user' | 'agent';
  text: string;
}

export default function Home() {
  const [interviews, setInterviews] = useState<Interview[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeTab, setActiveTab] = useState<'single' | 'multi'>('single');
  const [detail, setDetail] = useState<InterviewDetail | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);

  // Search state
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);

  // Chat state
  const [chatMessage, setChatMessage] = useState('');
  const [chatHistory, setChatHistory] = useState<ChatMessage[]>([]);
  const [sendingChat, setSendingChat] = useState(false);
  const [isAiExpanded, setIsAiExpanded] = useState(false);

  const chatEndRef = useRef<HTMLDivElement>(null);

  // Fetch interviews list
  const fetchInterviews = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/interviews');
      if (res.ok) {
        const data = await res.json();
        setInterviews(data);
        // Default select the first completed one if nothing is selected
        if (data.length > 0 && !selectedId) {
          setSelectedId(data[0].id);
        }
      }
    } catch (err) {
      console.error('Failed to load interviews', err);
    }
  };

  // Fetch single interview details
  const fetchDetail = async (id: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/interviews/${id}`);
      if (res.ok) {
        const data = await res.json();
        setDetail(data);
      }
    } catch (err) {
      console.error('Failed to load details', err);
    }
  };

  const handleDeleteInterview = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!window.confirm("Are you sure you want to delete this interview? This will delete all its data and notes permanently.")) {
      return;
    }
    
    try {
      const res = await fetch(`http://localhost:8000/api/interviews/${id}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        if (selectedId === id) {
          const remaining = interviews.filter(item => item.id !== id);
          if (remaining.length > 0) {
            setSelectedId(remaining[0].id);
          } else {
            setSelectedId(null);
            setDetail(null);
          }
        }
        setSelectedIds(prev => prev.filter(item => item !== id));
        fetchInterviews();
      } else {
        alert("Failed to delete interview.");
      }
    } catch (err) {
      console.error("Delete error", err);
      alert("Failed to delete interview due to a network error.");
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds(prev => {
      const isSelected = prev.includes(id);
      let updated;
      if (isSelected) {
        updated = prev.filter(item => item !== id);
      } else {
        updated = [...prev, id];
      }
      if (updated.length > 1) {
        setActiveTab('multi');
      } else if (updated.length === 0) {
        setActiveTab('single');
      }
      return updated;
    });
  };

  const selectAllInterviews = () => {
    const allIds = interviews.map(i => i.id);
    setSelectedIds(allIds);
    if (allIds.length > 1) {
      setActiveTab('multi');
    }
  };

  const clearSelection = () => {
    setSelectedIds([]);
    setActiveTab('single');
  };

  const handleSelectInterview = (id: string) => {
    setSelectedId(id);
    setActiveTab('single');
  };

  const handleBatchAction = async (actionType: 'compare' | 'trends' | 'compliance') => {
    const selectedFilenames = interviews
      .filter(i => selectedIds.includes(i.id))
      .map(i => i.filename);

    if (selectedFilenames.length === 0) return;

    let prompt = '';
    if (actionType === 'compare') {
      prompt = `Compare and contrast the feedback from these interviews: ${selectedFilenames.join(', ')}. What are the key similarities and differences?`;
    } else if (actionType === 'trends') {
      prompt = `Analyze these interviews: ${selectedFilenames.join(', ')} and identify the top 3 overall trends or concerns.`;
    } else if (actionType === 'compliance') {
      prompt = `Audit these interviews: ${selectedFilenames.join(', ')} for compliance, consent, and verify if any sensitive information or PII requires attention.`;
    }

    setChatHistory(prev => [...prev, { sender: 'user', text: prompt }]);
    setSendingChat(true);

    try {
      const res = await fetch('http://localhost:8000/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: prompt }),
      });
      if (res.ok) {
        const data = await res.json();
        setChatHistory(prev => [...prev, { sender: 'agent', text: data.response }]);
      } else {
        setChatHistory(prev => [...prev, { sender: 'agent', text: 'Error interacting with the analysis agent.' }]);
      }
    } catch (err) {
      console.error('Chat error', err);
      setChatHistory(prev => [...prev, { sender: 'agent', text: 'Connection to agent failed.' }]);
    } finally {
      setSendingChat(false);
    }
  };

  useEffect(() => {
    fetchInterviews();
  }, []);

  // Poll processing jobs if any are not completed/failed
  useEffect(() => {
    const hasActiveJobs = interviews.some(i => ['pending', 'transcribing', 'extracting'].includes(i.status));
    if (hasActiveJobs) {
      const interval = setInterval(() => {
        fetchInterviews();
        if (selectedId) {
          fetchDetail(selectedId);
        }
      }, 3000);
      return () => clearInterval(interval);
    }
  }, [interviews, selectedId]);

  useEffect(() => {
    if (selectedId) {
      fetchDetail(selectedId);
    }
  }, [selectedId]);

  // Scroll chat to bottom
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatHistory]);

  // Handle File Upload
  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (uploadFiles.length === 0) return;

    setUploading(true);
    let successCount = 0;
    let lastUploadedId = null;

    for (let i = 0; i < uploadFiles.length; i++) {
      const file = uploadFiles[i];
      const formData = new FormData();
      formData.append('file', file);

      try {
        const res = await fetch('http://localhost:8000/api/upload', {
          method: 'POST',
          body: formData,
        });
        if (res.ok) {
          const data = await res.json();
          successCount++;
          lastUploadedId = data.id;
        } else {
          console.error(`Failed to upload ${file.name}`);
        }
      } catch (err) {
        console.error(`Upload error for ${file.name}`, err);
      }
    }

    setUploading(false);
    setUploadFiles([]);

    // Reset file input
    const fileInput = document.getElementById('audio-file') as HTMLInputElement;
    if (fileInput) fileInput.value = '';

    await fetchInterviews();
    if (lastUploadedId) {
      setSelectedId(lastUploadedId);
      setActiveTab('single');
    }

    if (successCount === uploadFiles.length) {
      alert(`Successfully uploaded all ${successCount} files.`);
    } else if (successCount > 0) {
      alert(`Uploaded ${successCount} of ${uploadFiles.length} files successfully.`);
    } else {
      alert('Upload failed.');
    }
  };

  // Handle Similarity Search
  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;

    setSearching(true);
    try {
      const res = await fetch('http://localhost:8000/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: searchQuery }),
      });
      if (res.ok) {
        const data = await res.json();
        setSearchResults(data.results);
      }
    } catch (err) {
      console.error('Search error', err);
    } finally {
      setSearching(false);
    }
  };

  // Handle Chat message
  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatMessage.trim()) return;

    const userMsg = chatMessage;
    setChatMessage('');
    setChatHistory(prev => [...prev, { sender: 'user', text: userMsg }]);
    setSendingChat(true);

    try {
      const res = await fetch('http://localhost:8000/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: userMsg }),
      });
      if (res.ok) {
        const data = await res.json();
        setChatHistory(prev => [...prev, { sender: 'agent', text: data.response }]);
      } else {
        setChatHistory(prev => [...prev, { sender: 'agent', text: 'Error interacting with the analysis agent.' }]);
      }
    } catch (err) {
      console.error('Chat error', err);
      setChatHistory(prev => [...prev, { sender: 'agent', text: 'Connection to agent failed.' }]);
    } finally {
      setSendingChat(false);
    }
  };

  // Helper to render message text with bold tags and lists
  const renderMessageText = (text: string) => {
    if (!text) return null;

    // Split into lines first to detect lists
    const lines = text.split('\n');
    const elements: React.ReactNode[] = [];
    let currentList: React.ReactNode[] = [];

    const parseInlineStyles = (content: string) => {
      // Simple regex to parse **bold** text
      const parts = content.split(/(\*\*[^*]+\*\*)/g);
      return parts.map((part, i) => {
        if (part.startsWith('**') && part.endsWith('**')) {
          return <strong key={i}>{part.slice(2, -2)}</strong>;
        }
        return part;
      });
    };

    lines.forEach((line, index) => {
      const trimmedLine = line.trim();
      const isBullet = trimmedLine.startsWith('* ') || trimmedLine.startsWith('- ');

      if (isBullet) {
        // Remove bullet marker and parse inline bolding
        const bulletText = trimmedLine.substring(2);
        currentList.push(<li key={`li-${index}`} style={{ marginLeft: '20px', listStyleType: 'disc' }}>{parseInlineStyles(bulletText)}</li>);
      } else {
        // If we had a list active, push it first
        if (currentList.length > 0) {
          elements.push(<ul key={`ul-${index}`} style={{ margin: '8px 0', paddingLeft: '20px' }}>{currentList}</ul>);
          currentList = [];
        }
        
        if (trimmedLine === '') {
          // Empty line: add a spacer or just return
          elements.push(<div key={`spacer-${index}`} style={{ height: '8px' }} />);
        } else {
          elements.push(<p key={`p-${index}`} style={{ margin: '4px 0' }}>{parseInlineStyles(line)}</p>);
        }
      }
    });

    // If a list was open at the end, append it
    if (currentList.length > 0) {
      elements.push(<ul key="ul-end" style={{ margin: '8px 0', paddingLeft: '20px' }}>{currentList}</ul>);
    }

    return <div>{elements}</div>;
  };

  return (
    <main className={styles.mainContainer}>
      {/* Top Header */}
      <header className={styles.header}>
        <div className={styles.headerTitle}>
          <span className={styles.glowDot}></span>
          <h1>CareSense AI</h1>
          <span className={styles.subtext}>ADK 2.0 Agent Analyzer</span>
        </div>
      </header>

      {/* Main Grid Content */}
      <div className={`${styles.gridContainer} ${isAiExpanded ? styles.aiExpanded : ''}`}>

        {/* Column 1: Sidebar (Upload + List) */}
        <section className={`${styles.sidebar} glass`}>
          <div className={styles.sectionHeader}>
            <h2>Upload Audio</h2>
          </div>

          <form onSubmit={handleUpload} className={styles.uploadForm}>
            <label htmlFor="audio-file" className={styles.dropZone}>
              <span className={styles.dropZoneIcon}>🎵</span>
              <span className={styles.dropZoneText}>
                {uploadFiles.length > 0 ? `${uploadFiles.length} file(s) selected` : 'Select Audio File(s) (.mp3, .wav, .m4a)'}
              </span>
              <input
                type="file"
                id="audio-file"
                accept="audio/*"
                multiple
                onChange={(e) => {
                  if (e.target.files) {
                    setUploadFiles(Array.from(e.target.files));
                  }
                }}
                style={{ display: 'none' }}
              />
            </label>

            {uploadFiles.length > 0 && (
              <div className={styles.uploadPreviewList}>
                {uploadFiles.map((file, idx) => (
                  <div key={idx} className={styles.uploadPreviewItem}>
                    <span className={styles.previewName}>{file.name}</span>
                    <button 
                      type="button" 
                      onClick={() => setUploadFiles(prev => prev.filter((_, i) => i !== idx))}
                      className={styles.removePreviewBtn}
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            )}

            <button
              type="submit"
              className={styles.primaryButton}
              disabled={uploadFiles.length === 0 || uploading}
            >
              {uploading ? 'Uploading Files...' : 'Upload & Process'}
            </button>
          </form>

          <div className={styles.sectionHeader} style={{ marginTop: '24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h2>Interviews</h2>
            {interviews.length > 0 && (
              <div className={styles.batchSelectControls}>
                <button type="button" onClick={selectAllInterviews} className={styles.controlBtn}>All</button>
                {selectedIds.length > 0 && (
                  <button type="button" onClick={clearSelection} className={styles.controlBtn}>Clear</button>
                )}
              </div>
            )}
          </div>

          <div className={styles.interviewList}>
            {interviews.length === 0 ? (
              <p className={styles.emptyText}>No interviews uploaded yet.</p>
            ) : (
              interviews.map((item) => (
                <div
                  key={item.id}
                  className={`${styles.interviewItem} ${selectedId === item.id ? styles.activeItem : ''} ${selectedIds.includes(item.id) ? styles.checkedItem : ''}`}
                  onClick={() => handleSelectInterview(item.id)}
                >
                  <div className={styles.itemLeft}>
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(item.id)}
                      onChange={(e) => {
                        e.stopPropagation();
                        toggleSelect(item.id);
                      }}
                      className={styles.checkbox}
                    />
                    <div className={styles.interviewInfo}>
                      <p className={styles.filename}>{item.filename}</p>
                      <p className={styles.date}>{new Date(item.created_at).toLocaleDateString()}</p>
                    </div>
                  </div>
                  <div className={styles.itemRight}>
                    <span className={`${styles.statusBadge} ${styles[item.status]} ${['transcribing', 'extracting'].includes(item.status) ? 'pulse' : ''}`}>
                      {item.status}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => handleDeleteInterview(item.id, e)}
                      className={styles.deleteBtn}
                      title="Delete Interview"
                      aria-label="Delete Interview"
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                        <line x1="10" y1="11" x2="10" y2="17"></line>
                        <line x1="14" y1="11" x2="14" y2="17"></line>
                      </svg>
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Column 2: Detail Display Panel */}
        <section className={`${styles.detailPanel} glass`}>
          {selectedIds.length > 0 && (
            <div className={styles.tabHeader}>
              <button
                type="button"
                className={`${styles.tabBtn} ${activeTab === 'single' ? styles.activeTab : ''}`}
                onClick={() => setActiveTab('single')}
                disabled={!selectedId}
              >
                Single Interview
              </button>
              <button
                type="button"
                className={`${styles.tabBtn} ${activeTab === 'multi' ? styles.activeTab : ''}`}
                onClick={() => setActiveTab('multi')}
              >
                Multi-Workspace ({selectedIds.length})
              </button>
            </div>
          )}

          {activeTab === 'multi' && selectedIds.length > 0 ? (
            <div className={styles.workspaceContent}>
              <div className={styles.workspaceHeader}>
                <h2>Multi-Recording Workspace</h2>
                <p className={styles.subtext}>{selectedIds.length} recording(s) selected for batch analysis.</p>
              </div>

              <div className={styles.selectedFilesSection}>
                <h3>Selected Recordings</h3>
                <div className={styles.filesGrid}>
                  {interviews
                    .filter(i => selectedIds.includes(i.id))
                    .map(item => (
                      <div key={item.id} className={styles.selectedFileCard}>
                        <div className={styles.fileCardInfo}>
                          <span className={styles.fileIcon}>📄</span>
                          <span className={styles.fileNameText}>{item.filename}</span>
                        </div>
                        <button
                          type="button"
                          className={styles.removeFileBtn}
                          onClick={() => toggleSelect(item.id)}
                          title="Deselect"
                        >
                          ✕
                        </button>
                      </div>
                    ))}
                </div>
              </div>

              <div className={styles.batchActionsSection}>
                <h3>Batch AI Actions</h3>
                <p className={styles.actionHelp}>Trigger pre-configured instructions directly with the AI Assistant using the selected files.</p>
                
                <div className={styles.actionsGrid}>
                  <button 
                    type="button"
                    onClick={() => handleBatchAction('compare')}
                    className={styles.actionCard}
                    disabled={sendingChat}
                  >
                    <span className={styles.actionIcon}>📊</span>
                    <div className={styles.actionText}>
                      <h4>Compare & Contrast</h4>
                      <p>Analyze similarities, differences, and unique points across all selected interviews.</p>
                    </div>
                  </button>

                  <button 
                    type="button"
                    onClick={() => handleBatchAction('trends')}
                    className={styles.actionCard}
                    disabled={sendingChat}
                  >
                    <span className={styles.actionIcon}>📈</span>
                    <div className={styles.actionText}>
                      <h4>Identify Common Trends</h4>
                      <p>Extract the top 3 overall trends and recurring complaints across selected recordings.</p>
                    </div>
                  </button>

                  <button 
                    type="button"
                    onClick={() => handleBatchAction('compliance')}
                    className={styles.actionCard}
                    disabled={sendingChat}
                  >
                    <span className={styles.actionIcon}>🛡️</span>
                    <div className={styles.actionText}>
                      <h4>Compliance & PII Audit</h4>
                      <p>Run a governance audit check for PII, emails, phones, and consent across files.</p>
                    </div>
                  </button>
                </div>
              </div>
            </div>
          ) : detail ? (
            <div className={styles.detailContent}>
              <div className={styles.detailTitleBox}>
                <h2>{detail.filename}</h2>
                <p className={styles.statusDescription}>Status: <strong className={styles[`statusText_${detail.status}`]}>{detail.status}</strong></p>
              </div>

              {detail.status === 'completed' ? (
                <>
                  <div className={styles.panelSection}>
                    <h3>Summary</h3>
                    <div className={styles.summaryBox}>
                      <p>{detail.summary}</p>
                    </div>
                  </div>

                  <div className={styles.panelSection}>
                    <h3>Key Takeaways</h3>
                    <ul className={styles.takeawaysList}>
                      {detail.key_takeaways.map((item, index) => (
                        <li key={index} className={styles.takeawayItem}>
                          <span className={styles.takeawayBullet}>✦</span>
                          <p>{item}</p>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className={styles.panelSection} style={{ flexGrow: 1 }}>
                    <h3>Full Transcript</h3>
                    <div className={styles.transcriptBox}>
                      {detail.transcript?.split('\n').map((line, index) => {
                        const isInterviewer = line.startsWith('Interviewer:');
                        return (
                          <p
                            key={index}
                            className={`${styles.transcriptLine} ${isInterviewer ? styles.interviewerLine : styles.userLine}`}
                          >
                            <strong>{isInterviewer ? 'Interviewer' : 'User'}:</strong> {line.replace(/^(Interviewer|User):\s*/, '')}
                          </p>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : (
                <div className={styles.processingPlaceholder}>
                  <div className={styles.spinner}></div>
                  <p>Processing files in background... Current phase: <strong>{detail.status}</strong></p>
                </div>
              )}
            </div>
          ) : (
            <div className={styles.emptyPlaceholder}>
              <p>Select or upload an interview to view its transcript, structured summary, and takeaways.</p>
            </div>
          )}
        </section>

        {/* Column 3: Semantic Search & AI Assistant (Direct ADK Agent Interface) */}
        <section className={`${styles.assistantPanel} glass`}>
          {/* Tabs / Stacked View */}
          <div className={styles.panelSection} style={{ maxHeight: '45%' }}>
            <div className={styles.sectionHeader} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2>Semantic Search</h2>
              <button
                type="button"
                onClick={() => setIsAiExpanded(!isAiExpanded)}
                className={styles.expandBtn}
                title={isAiExpanded ? "Collapse AI Panel" : "Expand AI Panel"}
                aria-label={isAiExpanded ? "Collapse AI Panel" : "Expand AI Panel"}
              >
                {isAiExpanded ? (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="4 14 10 14 10 20"></polyline>
                    <polyline points="20 10 14 10 14 4"></polyline>
                    <line x1="14" y1="10" x2="21" y2="3"></line>
                    <line x1="10" y1="14" x2="3" y2="21"></line>
                  </svg>
                ) : (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="15 3 21 3 21 9"></polyline>
                    <polyline points="9 21 3 21 3 15"></polyline>
                    <line x1="21" y1="3" x2="14" y2="10"></line>
                    <line x1="3" y1="21" x2="10" y2="14"></line>
                  </svg>
                )}
              </button>
            </div>
            <form onSubmit={handleSearch} className={styles.searchBox}>
              <input
                type="text"
                placeholder="Search across all interviews..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className={styles.textInput}
              />
              <button type="submit" className={styles.searchButton} disabled={searching}>
                {searching ? '🔍' : 'Search'}
              </button>
            </form>

            <div className={styles.searchResults}>
              {searchResults.length === 0 ? (
                <p className={styles.emptyText}>{searchQuery ? 'No matching chunks found.' : 'Search for matching transcripts.'}</p>
              ) : (
                searchResults.map((result, idx) => (
                  <div key={idx} className={styles.searchResultItem}>
                    <p className={styles.resultMeta}>
                      <span>{result.filename}</span>
                      <span className={styles.scoreBadge}>Match: {(result.score * 100).toFixed(0)}%</span>
                    </p>
                    <p className={styles.resultText}>"{result.text}"</p>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className={styles.divider}></div>

          {/* ADK Agent Chat */}
          <div className={styles.chatSection} style={{ flexGrow: 1 }}>
            <div className={styles.sectionHeader}>
              <h2>Ask AI Assistant</h2>
            </div>

            <div className={styles.chatHistory}>
              {chatHistory.length === 0 && (
                <div className={styles.chatWelcome}>
                  <p>👋 I am your Interview Analysis Assistant, built on ADK 2.0.</p>
                  <p>I can perform semantic searches and analyze structured feedback across all transcripts. Ask me anything like:</p>
                  <ul>
                    <li>"What billing issues did the user encounter?"</li>
                    <li>"Summarize user feedback regarding search filter updates."</li>
                  </ul>
                </div>
              )}
              {chatHistory.map((msg, index) => (
                <div
                  key={index}
                  className={`${styles.chatBubble} ${msg.sender === 'user' ? styles.userBubble : styles.agentBubble}`}
                >
                  <p className={styles.bubbleSender}>{msg.sender === 'user' ? 'You' : 'Agent'}</p>
                  <div className={styles.bubbleText}>{renderMessageText(msg.text)}</div>
                </div>
              ))}
              {sendingChat && (
                <div className={`${styles.chatBubble} ${styles.agentBubble}`}>
                  <p className={styles.bubbleSender}>Agent</p>
                  <div className={styles.typingIndicator}>
                    <span></span><span></span><span></span>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            <form onSubmit={handleSendChat} className={styles.chatForm}>
              <input
                type="text"
                placeholder="Ask assistant..."
                value={chatMessage}
                onChange={(e) => setChatMessage(e.target.value)}
                className={styles.textInput}
                disabled={sendingChat}
              />
              <button type="submit" className={styles.primaryButton} style={{ width: 'auto', padding: '0 20px' }} disabled={sendingChat}>
                Send
              </button>
            </form>
          </div>

        </section>

      </div>
    </main>
  );
}
