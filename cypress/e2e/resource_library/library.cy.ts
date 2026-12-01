before(() => {
  cy.initDB();
});

const SEED = "resource_library/library";

/** Visit the library, optionally stubbing window.prompt / window.confirm before the page loads. */
const visitLibrary = (stubs: { prompt?: string; confirm?: boolean } = {}) => {
  cy.visit("/resources/library", {
    onBeforeLoad(win) {
      if (stubs.prompt !== undefined) cy.stub(win, "prompt").returns(stubs.prompt);
      if (stubs.confirm !== undefined) cy.stub(win, "confirm").returns(stubs.confirm);
    }
  });
};

const publishedTitles = () => cy.get(".library-list").last().find(".library-card-title");
const pendingSection = () => cy.get('section[aria-labelledby="library-pending-title"]');
const mineSection = () => cy.get('section[aria-labelledby="library-mine-title"]');

/**
 * tests for the resource library as a coordinator
 */
describe("coordinator resource library", () => {
  it("should list published resources newest first and the review queue", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login();
    visitLibrary();

    cy.contains(".library-title", /resource library/i).should("be.visible");
    cy.contains(".library-count", /2 resources/i);
    publishedTitles().then($titles => {
      expect($titles.toArray().map(el => el.innerText)).to.deep.equal(["Python Tutor", "Midterm 1 review packet"]);
    });

    // only the pending submission is in the queue, not the rejected one
    pendingSection().within(() => {
      cy.contains(/pending review \(1\)/i);
      cy.contains(".library-card-title", "Tree recursion practice set");
    });

    // coordinators can add, edit and archive
    cy.contains("button", /add resource/i).should("be.visible");
    cy.get(".library-list").last().find('[aria-label^="Edit"]').should("have.length", 2);
    cy.get(".library-list").last().find('[aria-label^="Archive"]').should("have.length", 2);
  });

  it("should filter by type and search", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login();
    visitLibrary();

    cy.contains(".library-chip", "PDF").click();
    publishedTitles().should("have.length", 1).and("contain", "Midterm 1 review packet");

    cy.contains(".library-chip", "All").click();
    // search matches the week tag as well as titles
    cy.get('input[aria-label="Search resources"]').type("week 5");
    publishedTitles().should("have.length", 1).and("contain", "Midterm 1 review packet");

    cy.get('input[aria-label="Search resources"]').clear().type("nothing matches this");
    cy.contains(".library-empty", /no resources match/i).should("be.visible");
  });

  it("should publish a submission when approved", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login();
    cy.intercept("POST", "/api/library/versions/*/review/").as("review");
    visitLibrary();

    pendingSection()
      .contains("button", /approve/i)
      .click();
    cy.wait("@review").its("response.statusCode").should("eq", 200);

    cy.contains(".library-notice", /approved and published/i).should("be.visible");
    pendingSection().should("not.exist");
    publishedTitles().first().should("have.text", "Tree recursion practice set");
  });

  it("should send the reason when rejecting", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login();
    cy.intercept("POST", "/api/library/versions/*/review/").as("review");
    visitLibrary({ prompt: "Please link the solutions too" });

    pendingSection()
      .contains("button", /reject/i)
      .click();
    cy.wait("@review").then(({ request, response }) => {
      expect(request.body).to.include({ status: "rejected", feedback: "Please link the solutions too" });
      expect(response?.statusCode).to.eq(200);
    });

    pendingSection().should("not.exist");
    cy.contains(".library-count", /2 resources/i);
  });

  it("should not reject when the reason prompt is cancelled", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login();
    cy.intercept("POST", "/api/library/versions/*/review/", cy.spy().as("review"));
    // a stubbed prompt returning null is a Cancel
    cy.visit("/resources/library", {
      onBeforeLoad(win) {
        cy.stub(win, "prompt").returns(null);
      }
    });

    pendingSection()
      .contains("button", /reject/i)
      .click();
    cy.get("@review").should("not.have.been.called");
    pendingSection().should("exist");
  });

  it("should hide a resource when archived", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login();
    cy.intercept("POST", "/api/library/resources/*/archive/").as("archive");
    visitLibrary({ confirm: true });

    cy.get('[aria-label="Archive Python Tutor"]').click();
    cy.wait("@archive").its("response.statusCode").should("eq", 200);

    cy.contains(".library-notice", /archived "python tutor"/i).should("be.visible");
    publishedTitles().should("have.length", 1).and("not.contain", "Python Tutor");
  });
});

/**
 * tests for the resource library as a mentor
 */
describe("mentor resource library", () => {
  it("should show own submissions with reviewer feedback and no coordinator controls", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login({ username: "demo_mentor", password: "pass" });
    visitLibrary();

    mineSection().within(() => {
      cy.contains(/your submissions \(2\)/i);
      cy.contains(".library-card", "Tree recursion practice set").contains(/waiting for review/i);
      cy.contains(".library-card", "Lab 3 hints").within(() => {
        cy.contains(/not approved/i);
        cy.contains("Already in the lab spec.");
      });
    });

    pendingSection().should("not.exist");
    cy.get('[aria-label^="Archive"]').should("not.exist");
    // can edit only the resource they uploaded
    cy.get('[aria-label^="Edit"]').should("have.length", 1).and("have.attr", "aria-label", "Edit Python Tutor");
  });

  it("should submit a new resource for review", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login({ username: "demo_mentor", password: "pass" });
    cy.intercept("POST", "/api/library/resources/").as("create");
    visitLibrary();

    cy.contains("button", /add resource/i).click();
    cy.get(".library-modal").within(() => {
      cy.contains("button", /add resource/i).should("be.disabled");
      cy.get('input[placeholder^="e.g."]').type("Recursion walkthrough");
      cy.contains('[role="radio"]', "Link").click();
      cy.get('input[type="url"]').type("https://www.youtube.com/watch?v=abc");
      cy.get("select").select("Week 4");
      cy.contains("button", /add resource/i).click();
    });

    cy.wait("@create").then(({ request, response }) => {
      expect(request.body).to.include({ title: "Recursion walkthrough", resourceType: "file" });
      expect(request.body.course).to.be.a("number");
      expect(request.body.tags).to.deep.equal(["week 4"]);
      expect(response?.statusCode).to.eq(201);
    });

    cy.contains(".library-notice", /submitted for review/i).should("be.visible");
    // pending, so not in the published list yet, but in your submissions
    cy.contains(".library-count", /2 resources/i);
    mineSection()
      .contains(".library-card", "Recursion walkthrough")
      .contains(/waiting for review/i);
  });

  it("should upload a file and submit it for review", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login({ username: "demo_mentor", password: "pass" });
    cy.intercept("POST", "/api/library/uploads/").as("upload");
    cy.intercept("POST", "/api/library/resources/").as("create");
    visitLibrary();

    cy.contains("button", /add resource/i).click();
    cy.get(".library-modal").within(() => {
      cy.get('input[placeholder^="e.g."]').type("Recursion notes");
      // the input is visually hidden inside the drop zone, hence force
      cy.get(".library-dropzone-input").selectFile(
        { contents: Cypress.Buffer.from("%PDF-1.4 test"), fileName: "notes.pdf" },
        { force: true }
      );
      cy.contains(".library-dropzone-text", "notes.pdf");
      cy.contains("button", /add resource/i).click();
    });

    // the file is uploaded first, then the resource is created with the returned ref
    cy.wait("@upload").its("response.statusCode").should("eq", 201);
    cy.wait("@create").then(({ request, response }) => {
      expect(request.body.fileRef).to.match(/^s3:library\/\d+\/[0-9a-f]{32}\.pdf$/);
      expect(request.body.resourceType).to.eq("pdf");
      expect(response?.statusCode).to.eq(201);
    });
    mineSection()
      .contains(".library-card", "Recursion notes")
      .contains(/waiting for review/i);
  });

  it("should show the server's error in the form", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login({ username: "demo_mentor", password: "pass" });
    // the browser's url check would block a bad link, so fake the server's 400 instead
    cy.intercept("POST", "/api/library/resources/", {
      statusCode: 400,
      body: { file_ref: ["Must be a link starting with http:// or https://."] }
    });
    visitLibrary();

    cy.contains("button", /add resource/i).click();
    cy.get(".library-modal").within(() => {
      cy.get('input[placeholder^="e.g."]').type("Bad link");
      // PDF starts on the file upload; switch to pasting a link
      cy.contains("button", /paste a link instead/i).click();
      cy.get('input[type="url"]').type("https://example.com");
      cy.contains("button", /add resource/i).click();
      cy.contains('[role="alert"]', /must be a link/i).should("be.visible");
    });
  });

  it("should keep the published version live while an edit is pending", () => {
    cy.setupDB(SEED, "setup_library", { mutate: true });
    cy.login({ username: "demo_mentor", password: "pass" });
    cy.intercept("POST", "/api/library/resources/*/versions/").as("edit");
    visitLibrary();

    cy.get('[aria-label="Edit Python Tutor"]').click();
    cy.get(".library-modal").within(() => {
      cy.contains(/edit resource/i);
      // starts from the published version
      cy.get('input[placeholder^="e.g."]').should("have.value", "Python Tutor").clear().type("Python Tutor (new)");
      // week can't change in an edit
      cy.get("select").should("not.exist");
      cy.contains("button", /submit edit/i).click();
    });
    cy.wait("@edit").its("response.statusCode").should("eq", 201);

    publishedTitles().should("contain", "Python Tutor").and("not.contain", "Python Tutor (new)");
    mineSection()
      .contains(".library-card", "Python Tutor (new)")
      .contains(/waiting for review/i);
  });
});

/**
 * tests for the resource library as a user with no role in the course
 */
describe("student resource library", () => {
  it("should only show published resources", () => {
    cy.setupDB(SEED, "setup_library");
    cy.login({ username: "demo_student", password: "pass" });
    visitLibrary();

    cy.contains(".library-count", /2 resources/i);
    cy.contains("button", /add resource/i).should("not.exist");
    cy.get('[aria-label^="Edit"], [aria-label^="Archive"]').should("not.exist");
    pendingSection().should("not.exist");
    mineSection().should("not.exist");
  });
});
